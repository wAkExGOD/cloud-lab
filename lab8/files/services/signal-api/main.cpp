#include <charconv>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#include <httplib.h>
#include <nlohmann/json.hpp>

#include "quant/indicators.hpp"
#include "quant/tickgen.hpp"

namespace {
using nlohmann::json;

std::string required(const char* name) {
  const char* value = std::getenv(name);
  if (!value || !*value) {
    throw std::invalid_argument(std::string("missing environment variable: ") + name);
  }
  return value;
}

template <typename Number>
Number setting(const char* name, Number min, Number max) {
  const auto input = required(name);
  const auto end = input.data() + input.size();
  Number value{};
  const auto parsed = std::from_chars(input.data(), end, value);
  if (parsed.ec != std::errc{} || parsed.ptr != end || value < min || value > max) {
    throw std::invalid_argument(std::string("invalid environment variable: ") + name);
  }
  return value;
}
}  // namespace

int main() {
  try {
    const auto symbol = required("SYMBOL");
    const char* hostname = std::getenv("HOSTNAME");
    const std::string instance = hostname && *hostname ? hostname : "local";
    const auto seed = setting<std::uint64_t>("SEED", 0, UINT64_MAX);
    const auto base = setting<std::int64_t>("BASE", 1, 1'000'000'000);
    const auto step = setting<std::int64_t>("STEP", 0, 1'000'000);
    const auto interval = setting<std::int64_t>("INTERVAL", 1, 86'400'000);
    const auto count = setting<std::size_t>("SIGNAL_COUNT", 2, 100'000);
    const auto sma_window = setting<std::size_t>("SMA", 1, count);
    const auto rsi_window = setting<std::size_t>("RSI", 1, count - 1);
    const auto low = setting<int>("RSI_LOW", 0, 100);
    const auto high = setting<int>("RSI_HIGH", low + 1, 100);

    quant::TickGenerator generator(symbol, seed, base, step, interval);
    std::vector<double> prices;
    prices.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
      prices.push_back(generator.next().price_cents / 100.0);
    }
    const double last = prices.back();
    const double sma = quant::sma(prices, sma_window).back();
    const double rsi = quant::rsi(prices, rsi_window);
    const auto signal = json{
        {"symbol", symbol}, {"count", count}, {"last", last}, {"sma", sma}, {"rsi", rsi},
        {"rsi_low", low}, {"rsi_high", high}, {"trend", last > sma ? "up" : "down"},
        {"decision", rsi < low ? "buy" : rsi > high ? "sell" : "hold"}, {"instance", instance}
    }.dump();

    httplib::Server server;
    server.Get("/health", [&](const httplib::Request&, httplib::Response& response) {
      response.set_content(json{{"status", "ok"}, {"service", "signal-api"},
                                {"instance", instance}}.dump(), "application/json");
    });
    server.Get(R"(/v1/signal/([^/]+))",
               [&](const httplib::Request& request, httplib::Response& response) {
      if (request.matches[1] != symbol) {
        response.status = 404;
        response.set_content(R"({"error":"unknown symbol"})", "application/json");
        return;
      }
      response.set_content(signal, "application/json");
    });
    if (!server.listen("0.0.0.0", 8080)) {
      throw std::runtime_error("cannot listen on port 8080");
    }
  } catch (const std::exception& error) {
    std::cerr << "signal-api: " << error.what() << '\n';
    return 1;
  }
}
