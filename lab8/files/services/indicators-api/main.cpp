// indicators-api: REST-микросервис расчёта индикаторов на базе quant_core.
// Конфигурация — через переменные окружения (принцип «двенадцати факторов»).
#include <httplib.h>

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <nlohmann/json.hpp>
#include <string>
#include <vector>

#include "quant/indicators.hpp"
#include "quant/stats.hpp"
#include "quant/tickgen.hpp"

using json = nlohmann::json;

static std::string env(const char* name, const char* def) {
  const char* v = std::getenv(name);
  return v ? v : def;
}

// Единый формат ошибки: {"error": "...", "status": код}
static void fail(httplib::Response& res, int status, const std::string& msg) {
  res.status = status;
  res.set_content(json{{"error", msg}, {"status", status}}.dump(), "application/json");
}

static json compute(const std::vector<double>& p, std::size_t n_sma, std::size_t n_ema, std::size_t n_rsi) {
  return json{{"count", p.size()},
              {"last", p.back()},
              {"sma", {{"window", n_sma}, {"value", quant::sma(p, n_sma).back()}}},
              {"ema", {{"window", n_ema}, {"value", quant::ema(p, n_ema).back()}}},
              {"rsi", {{"period", n_rsi}, {"value", quant::rsi(p, n_rsi)}}},
              {"volatility", quant::volatility(p)},
              {"max_drawdown", quant::max_drawdown(p)}};
}

static bool query_integer(const httplib::Request& req, const char* name, int& value) {
  if (!req.has_param(name)) return true;
  const std::string text = req.get_param_value(name);
  const char* end = text.data() + text.size();
  const auto parsed = std::from_chars(text.data(), end, value);
  return parsed.ec == std::errc{} && parsed.ptr == end;
}

static bool body_window(const json& body, const char* name, std::size_t& window) {
  const auto field = body.find(name);
  if (field == body.end()) return true;
  if (!field->is_number_integer()) return false;
  const double value = field->get<double>();
  if (value < 1 || value > std::numeric_limits<int>::max()) return false;
  window = static_cast<std::size_t>(value);
  return true;
}

int main() {
  const int port = std::stoi(env("PORT", "8080"));
  const std::string symbol = env("SYMBOL", "ALFA");
  const unsigned long long seed = std::stoull(env("SEED", "1037"));
  const long long base = std::stoll(env("BASE", "5750"));
  const long long step = std::stoll(env("STEP", "10"));
  const long long interval = std::stoll(env("INTERVAL", "500"));
  const std::string instance = env("HOSTNAME", "local");

  httplib::Server svr;
  svr.set_error_handler([](const httplib::Request&, httplib::Response& res) {
    if (!res.body.empty()) return;
    fail(res, res.status, res.status == 404 ? "ресурс не найден" : "ошибка обработки HTTP-запроса");
  });

  // Журнал запросов: метод, путь, код ответа
  svr.set_logger([](const httplib::Request& req, const httplib::Response& res) {
    std::printf("%s %s -> %d\n", req.method.c_str(), req.path.c_str(), res.status);
    std::fflush(stdout);
  });

  // 1. Проверка работоспособности (используется балансировщиком и оркестратором)
  svr.Get("/health", [&](const httplib::Request&, httplib::Response& res) {
    res.set_content(json{{"status", "ok"}, {"service", "indicators-api"}, {"instance", instance}}.dump(),
                    "application/json");
  });

  // 2. Расчёт по переданному ряду цен
  svr.Post("/v1/indicators", [](const httplib::Request& req, httplib::Response& res) {
    json body;
    try {
      body = json::parse(req.body);
    } catch (const json::exception&) {
      return fail(res, 400, "тело запроса не является корректным JSON");
    }
    if (!body.contains("prices") || !body["prices"].is_array())
      return fail(res, 400, "поле prices обязательно и должно быть массивом");
    std::vector<double> p;
    p.reserve(body["prices"].size());
    for (const auto& x : body["prices"]) {
      if (!x.is_number()) return fail(res, 400, "цены должны быть положительными числами");
      const double price = x.get<double>();
      if (!std::isfinite(price) || price <= 0) return fail(res, 400, "цены должны быть положительными числами");
      p.push_back(price);
    }
    std::size_t n_sma = 5, n_ema = 10, n_rsi = 14;
    if (!body_window(body, "sma", n_sma) || !body_window(body, "ema", n_ema) || !body_window(body, "rsi", n_rsi))
      return fail(res, 400, "окна должны быть целыми числами в диапазоне 1..2147483647");
    const std::size_t need = std::max({n_sma, n_ema, n_rsi + 1, std::size_t{3}});
    if (p.size() < need) return fail(res, 422, "ряд короче наибольшего окна: нужно не менее " + std::to_string(need));
    res.set_content(compute(p, n_sma, n_ema, n_rsi).dump(), "application/json");
  });

  // Общая проверка инструмента и размера ряда для двух ресурсов.
  auto series_count = [&](const httplib::Request& req, httplib::Response& res) {
    if (req.matches[1] != symbol) {
      fail(res, 404, "инструмент не найден: " + std::string(req.matches[1]));
      return 0;
    }
    int count = 1000;
    if (!query_integer(req, "count", count) || count < 30 || count > 100000) {
      fail(res, 400, "count должен быть целым числом в диапазоне 30..100000");
      return 0;
    }
    return count;
  };
  auto make_prices = [&](int count) {
    quant::TickGenerator gen(symbol, seed, base, step, interval);
    std::vector<double> p;
    p.reserve(count);
    for (int i = 0; i < count; ++i) p.push_back(static_cast<double>(gen.next().price_cents) / 100.0);
    return p;
  };

  svr.Get(R"(/v1/series/([A-Z]+))", [&](const httplib::Request& req, httplib::Response& res) {
    const int count = series_count(req, res);
    if (count == 0) return;
    int n_sma = 5, n_ema = 10, n_rsi = 14;
    if (!query_integer(req, "sma", n_sma) || !query_integer(req, "ema", n_ema) || !query_integer(req, "rsi", n_rsi)
        || std::min({n_sma, n_ema, n_rsi}) < 1)
      return fail(res, 400, "окна должны быть целыми числами в диапазоне 1..2147483647");
    if (n_sma > count || n_ema > count || n_rsi >= count)
      return fail(res, 400, "для sma и ema нужно не более count, для rsi — меньше count");
    json out = compute(make_prices(count), n_sma, n_ema, n_rsi);
    out["symbol"] = symbol;
    res.set_content(out.dump(), "application/json");
  });

  svr.Get(R"(/v1/series/([A-Z]+)/returns)", [&](const httplib::Request& req, httplib::Response& res) {
    const int count = series_count(req, res);
    if (count == 0) return;
    const auto returns = quant::log_returns(make_prices(count));
    const auto [low, high] = std::minmax_element(returns.begin(), returns.end());
    const auto positive = std::count_if(returns.begin(), returns.end(), [](double value) { return value > 0; });
    const json out{{"symbol", symbol}, {"count", count},
                   {"mean", quant::mean(returns)}, {"stddev", quant::stddev(returns)},
                   {"min", *low}, {"max", *high}, {"positive", positive}};
    res.set_content(out.dump(), "application/json");
  });

  std::printf("indicators-api: инструмент %s, порт %d\n", symbol.c_str(), port);
  std::fflush(stdout);
  return svr.listen("0.0.0.0", port) ? 0 : 1;
}
