// quote-client: демонстрация четырёх типов вызовов gRPC и срока ожидания (deadline).
#include <grpcpp/grpcpp.h>

#include <chrono>
#include <cstdio>
#include <string>

#include "quant/tickgen.hpp"
#include "quote.grpc.pb.h"

using namespace quant::v1;
using namespace std::chrono;

int main(int argc, char** argv) {
  std::string target = "localhost:50051", symbol = "ALFA";
  int count = 1000, sma = 6, rsi = 9, deadline_ms = 2000, delay_ms = 0, batch_size = 10;
  long long seed = 1037, base = 5750, step = 10, interval = 500;  // параметры генератора варианта
  std::string only = "all";  // all выполняет четыре исходных вызова, batches запускается отдельно
  for (int i = 1; i + 1 < argc; i += 2) {
    const std::string k = argv[i], v = argv[i + 1];
    if (k == "--target") target = v;
    else if (k == "--symbol") symbol = v;
    else if (k == "--count") count = std::stoi(v);
    else if (k == "--sma") sma = std::stoi(v);
    else if (k == "--rsi") rsi = std::stoi(v);
    else if (k == "--deadline-ms") deadline_ms = std::stoi(v);
    else if (k == "--delay-ms") delay_ms = std::stoi(v);
    else if (k == "--seed") seed = std::stoll(v);
    else if (k == "--base") base = std::stoll(v);
    else if (k == "--step") step = std::stoll(v);
    else if (k == "--interval") interval = std::stoll(v);
    else if (k == "--only") only = v;
    else if (k == "--batch") batch_size = std::stoi(v);
  }
  if (only != "all" && only != "unary" && only != "stream" && only != "upload" &&
      only != "bidi" && only != "batches") {
    std::fprintf(stderr, "неизвестный режим: %s\n", only.c_str());
    return 2;
  }
  auto channel = grpc::CreateChannel(target, grpc::InsecureChannelCredentials());
  auto stub = QuoteService::NewStub(channel);

  const auto want = [&](const char* name) { return only == "all" || only == name; };

  if (want("unary")) {  // 1. Унарный вызов
    grpc::ClientContext ctx;
    ctx.set_deadline(system_clock::now() + milliseconds(deadline_ms));
    IndicatorRequest req;
    req.set_symbol(symbol); req.set_count(count); req.set_sma(sma); req.set_rsi(rsi);
    IndicatorReply rep;
    const grpc::Status st = stub->GetIndicators(&ctx, req, &rep);
    if (!st.ok()) { std::printf("GetIndicators: код %d, %s\n", st.error_code(), st.error_message().c_str()); return 1; }
    std::printf("unary   : %s count=%d last=%.2f sma=%.4f rsi=%.4f (запрос %zu байт, статус 0)\n", rep.symbol().c_str(),
                rep.count(), rep.last(), rep.sma(), rep.rsi(), req.ByteSizeLong());
  }
  if (want("stream")) {  // 2. Поток от сервера со сроком ожидания
    grpc::ClientContext ctx;
    ctx.set_deadline(system_clock::now() + milliseconds(deadline_ms));
    StreamRequest req;
    req.set_symbol(symbol); req.set_count(count); req.set_delay_ms(delay_ms);
    auto reader = stub->StreamTicks(&ctx, req);
    Quote q;
    int n = 0;
    std::size_t bytes = 0;
    while (reader->Read(&q)) {
      ++n;
      bytes += q.ByteSizeLong();
    }
    const grpc::Status st = reader->Finish();
    std::printf("stream  : получено %d котировок в %d сообщениях, Protobuf %zu байт, статус %d (%s)\n",
                n, n, bytes, st.error_code(), st.ok() ? "OK" : st.error_message().c_str());
    if (!st.ok()) return 1;
  }
  if (only == "batches") {  // 5. Пакеты от сервера
    grpc::ClientContext ctx;
    ctx.set_deadline(system_clock::now() + milliseconds(deadline_ms));
    BatchRequest req;
    req.set_symbol(symbol);
    req.set_count(count);
    req.set_batch_size(batch_size);
    auto reader = stub->StreamBatches(&ctx, req);
    QuoteBatch batch;
    int quotes = 0, messages = 0;
    std::size_t bytes = 0;
    while (reader->Read(&batch)) {
      quotes += batch.quotes_size();
      ++messages;
      bytes += batch.ByteSizeLong();
    }
    const grpc::Status status = reader->Finish();
    std::printf("batches : получено %d котировок в %d сообщениях, Protobuf %zu байт, статус %d (%s)\n",
                quotes, messages, bytes, status.error_code(), status.ok() ? "OK" : status.error_message().c_str());
    if (!status.ok()) return 1;
  }
  if (want("upload")) {  // 3. Поток от клиента
    grpc::ClientContext ctx;
    ctx.set_deadline(system_clock::now() + milliseconds(deadline_ms));
    UploadSummary sum;
    auto writer = stub->UploadTicks(&ctx, &sum);
    quant::TickGenerator g(symbol, static_cast<unsigned long long>(seed), base, step, interval);
    for (int i = 0; i < 100; ++i) {
      const auto t = g.next();
      Quote q; q.set_symbol(t.symbol); q.set_ts_ms(t.ts_ms); q.set_price_cents(t.price_cents); q.set_volume(t.volume);
      if (!writer->Write(q)) break;
    }
    writer->WritesDone();
    const grpc::Status st = writer->Finish();
    if (!st.ok()) {
      std::printf("UploadTicks: код %d, %s\n", st.error_code(), st.error_message().c_str());
      return 1;
    }
    std::printf("upload  : received=%d min=%.2f max=%.2f mean=%.4f (статус %d)\n", sum.received(), sum.min_price(),
                sum.max_price(), sum.mean_price(), st.error_code());
  }
  if (want("bidi")) {  // 4. Двунаправленный поток
    grpc::ClientContext ctx;
    ctx.set_deadline(system_clock::now() + milliseconds(deadline_ms));
    auto stream = stub->LiveIndicators(&ctx);
    quant::TickGenerator g(symbol, static_cast<unsigned long long>(seed), base, step, interval);
    IndicatorReply r;
    for (int i = 0; i < 12; ++i) {
      const auto t = g.next();
      Quote q; q.set_symbol(t.symbol); q.set_price_cents(t.price_cents);
      if (!stream->Write(q) || !stream->Read(&r)) break;
    }
    stream->WritesDone();
    const grpc::Status st = stream->Finish();
    if (!st.ok()) {
      std::printf("LiveIndicators: код %d, %s\n", st.error_code(), st.error_message().c_str());
      return 1;
    }
    std::printf("bidi    : после %d котировок last=%.2f sma=%.4f rsi=%.4f (статус %d)\n",
                r.count(), r.last(), r.sma(), r.rsi(), st.error_code());
  }
  return 0;
}
