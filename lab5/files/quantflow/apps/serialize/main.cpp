// serialize-bench: сравнение JSON и Protocol Buffers на котировках варианта.
#include <chrono>
#include <cstdio>
#include <fstream>
#include <string>

#include <nlohmann/json.hpp>

#include "quant/tickgen.hpp"
#include "tick.pb.h"

using Clock = std::chrono::steady_clock;

int main(int argc, char** argv) {
  std::string symbol = "ALFA";
  unsigned long long seed = 1037;
  long long base = 5750, step = 10, interval = 500;
  long count = 1000;
  std::string read_path;
  for (int i = 1; i + 1 < argc; i += 2) {
    const std::string k = argv[i], v = argv[i + 1];
    if (k == "--symbol") symbol = v;
    else if (k == "--seed") seed = std::stoull(v);
    else if (k == "--base") base = std::stoll(v);
    else if (k == "--step") step = std::stoll(v);
    else if (k == "--interval") interval = std::stoll(v);
    else if (k == "--count") count = std::stol(v);
    else if (k == "--read-pb") read_path = v;
  }
  if (!read_path.empty()) {
    std::ifstream input(read_path, std::ios::binary);
    quant::v1::TickBatch saved;
    if (!input || !saved.ParseFromIstream(&input) || saved.ticks_size() == 0) {
      std::fprintf(stderr, "не удалось прочитать непустой TickBatch: %s\n", read_path.c_str());
      return 1;
    }
    int with_volume = 0, with_venue = 0;
    for (const auto& tick : saved.ticks()) {
      with_volume += tick.volume() != 0;
      with_venue += !tick.venue().empty();
    }
    const auto& first = saved.ticks(0);
    std::printf("read ok          %d ticks\n", saved.ticks_size());
    std::printf("first tick       %s, ts_ms=%lld, price_cents=%lld, volume=%lld, venue=\"%s\"\n",
                first.symbol().c_str(), static_cast<long long>(first.ts_ms()),
                static_cast<long long>(first.price_cents()), static_cast<long long>(first.volume()),
                first.venue().c_str());
    std::printf("nonzero volumes  %d\nnonempty venues  %d\n", with_volume, with_venue);
    return 0;
  }
  quant::TickGenerator gen(symbol, seed, base, step, interval);
  nlohmann::json arr = nlohmann::json::array();
  quant::v1::TickBatch batch;
  for (long i = 0; i < count; ++i) {
    const quant::Tick t = gen.next();
    arr.push_back({{"symbol", t.symbol}, {"ts_ms", t.ts_ms}, {"price_cents", t.price_cents}, {"volume", t.volume}});
    auto* pt = batch.add_ticks();
    pt->set_symbol(t.symbol);
    pt->set_ts_ms(t.ts_ms);
    pt->set_price_cents(t.price_cents);
    pt->set_volume(t.volume);
    pt->set_venue("LOCAL");
  }

  auto t0 = Clock::now();
  const std::string json_text = arr.dump();
  auto t1 = Clock::now();
  std::string pb_bytes;
  batch.SerializeToString(&pb_bytes);
  auto t2 = Clock::now();

  const auto parsed_json = nlohmann::json::parse(json_text);
  auto t3 = Clock::now();
  quant::v1::TickBatch parsed_pb;
  parsed_pb.ParseFromString(pb_bytes);
  auto t4 = Clock::now();

  const bool same = parsed_json.size() == static_cast<size_t>(parsed_pb.ticks_size()) &&
                    parsed_json.back()["price_cents"].get<long long>() == parsed_pb.ticks(count - 1).price_cents();
  auto us = [](auto a, auto b) { return std::chrono::duration<double, std::micro>(b - a).count(); };
  std::printf("ticks            %ld\n", count);
  std::printf("json   bytes     %zu\n", json_text.size());
  std::printf("proto  bytes     %zu\n", pb_bytes.size());
  std::printf("ratio  json/pb   %.2f\n", static_cast<double>(json_text.size()) / pb_bytes.size());
  std::printf("encode json/pb   %.0f / %.0f мкс\n", us(t0, t1), us(t1, t2));
  std::printf("decode json/pb   %.0f / %.0f мкс\n", us(t2, t3), us(t3, t4));
  std::printf("roundtrip ok     %s\n", same ? "yes" : "no");

  // Первая котировка в виде байтов protobuf — для ручного разбора в лабораторной работе
  quant::v1::Tick first = batch.ticks(0);
  std::string one;
  first.SerializeToString(&one);
  std::printf("first tick hex   ");
  for (unsigned char c : one) std::printf("%02x ", c);
  std::printf("(%zu байт)\n", one.size());
  std::ofstream("ticks.json") << json_text;
  std::ofstream("ticks.pb", std::ios::binary) << pb_bytes;
  return 0;
}
