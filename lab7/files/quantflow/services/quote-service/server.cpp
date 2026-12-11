// quote-server: gRPC-сервис котировок с четырьмя типами вызовов.
#include <grpcpp/grpcpp.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>

#include "quant/indicators.hpp"
#include "quant/stats.hpp"
#include "quant/tickgen.hpp"
#include "quote.grpc.pb.h"

using grpc::ServerContext;
using grpc::Status;
using grpc::StatusCode;
using namespace quant::v1;

static std::string env(const char* n, const char* d) { const char* v = std::getenv(n); return v ? v : d; }

static void fill_quote(Quote* quote, const quant::Tick& tick) {
  quote->set_symbol(tick.symbol);
  quote->set_ts_ms(tick.ts_ms);
  quote->set_price_cents(tick.price_cents);
  quote->set_volume(tick.volume);
}

static Status stream_stopped(const char* method, int sent) {
  std::printf("%s: передача остановлена после %d котировок\n", method, sent);
  std::fflush(stdout);
  return Status(StatusCode::CANCELLED, "поток закрыт");
}

class QuoteServiceImpl final : public QuoteService::Service {
 public:
  QuoteServiceImpl()
      : symbol_(env("SYMBOL", "ALFA")), seed_(std::stoull(env("SEED", "1037"))),
        base_(std::stoll(env("BASE", "5750"))), step_(std::stoll(env("STEP", "10"))),
        interval_(std::stoll(env("INTERVAL", "500"))) {}

  // 1. Унарный вызов
  Status GetIndicators(ServerContext*, const IndicatorRequest* req, IndicatorReply* rep) override {
    if (req->symbol() != symbol_) return Status(StatusCode::NOT_FOUND, "неизвестный инструмент " + req->symbol());
    if (req->count() <= req->rsi() || req->sma() < 1 || req->rsi() < 1 || req->count() < req->sma())
      return Status(StatusCode::INVALID_ARGUMENT, "count должен превышать окна sma и rsi");
    quant::TickGenerator g(symbol_, seed_, base_, step_, interval_);
    std::vector<double> p;
    for (int i = 0; i < req->count(); ++i) p.push_back(g.next().price_cents / 100.0);
    rep->set_symbol(symbol_);
    rep->set_count(req->count());
    rep->set_last(p.back());
    rep->set_sma(quant::sma(p, req->sma()).back());
    rep->set_rsi(quant::rsi(p, req->rsi()));
    return Status::OK;
  }

  // 2. Сервер передаёт поток; ctx->IsCancelled() учитывает отмену и истечение срока
  Status StreamTicks(ServerContext* ctx, const StreamRequest* req, grpc::ServerWriter<Quote>* w) override {
    if (req->symbol() != symbol_) return Status(StatusCode::NOT_FOUND, "неизвестный инструмент " + req->symbol());
    if (req->count() <= 0 || req->delay_ms() < 0)
      return Status(StatusCode::INVALID_ARGUMENT, "count должен быть положительным, delay_ms неотрицательным");
    quant::TickGenerator g(symbol_, seed_, base_, step_, interval_);
    for (int i = 0; i < req->count(); ++i) {
      if (ctx->IsCancelled()) return stream_stopped("StreamTicks", i);
      Quote q;
      fill_quote(&q, g.next());
      if (!w->Write(q)) return stream_stopped("StreamTicks", i);
      if (i + 1 == req->count()) break;
      for (int remaining = req->delay_ms(); remaining > 0;) {
        if (ctx->IsCancelled()) return stream_stopped("StreamTicks", i + 1);
        const int pause = std::min(remaining, 20);
        std::this_thread::sleep_for(std::chrono::milliseconds(pause));
        remaining -= pause;
      }
    }
    return Status::OK;
  }

  Status StreamBatches(ServerContext* ctx, const BatchRequest* req, grpc::ServerWriter<QuoteBatch>* writer) override {
    if (req->symbol() != symbol_) return Status(StatusCode::NOT_FOUND, "неизвестный инструмент " + req->symbol());
    if (req->count() <= 0 || req->batch_size() <= 0)
      return Status(StatusCode::INVALID_ARGUMENT, "count и batch_size должны быть положительными");
    quant::TickGenerator generator(symbol_, seed_, base_, step_, interval_);
    QuoteBatch batch;
    int sent = 0;
    for (int i = 0; i < req->count(); ++i) {
      if (ctx->IsCancelled()) return stream_stopped("StreamBatches", sent);
      fill_quote(batch.add_quotes(), generator.next());
      if (batch.quotes_size() == req->batch_size() || i + 1 == req->count()) {
        if (!writer->Write(batch)) return stream_stopped("StreamBatches", sent);
        sent += batch.quotes_size();
        batch.Clear();
      }
    }
    return Status::OK;
  }

  // 3. Клиент передаёт поток; сервер отвечает одной сводкой
  Status UploadTicks(ServerContext* ctx, grpc::ServerReader<Quote>* r, UploadSummary* s) override {
    Quote q;
    std::vector<double> p;
    while (r->Read(&q)) p.push_back(q.price_cents() / 100.0);
    if (ctx->IsCancelled()) return Status(StatusCode::CANCELLED, "поток закрыт");
    if (p.empty()) return Status(StatusCode::INVALID_ARGUMENT, "пустой поток");
    s->set_received(static_cast<int>(p.size()));
    s->set_min_price(*std::min_element(p.begin(), p.end()));
    s->set_max_price(*std::max_element(p.begin(), p.end()));
    s->set_mean_price(quant::mean(p));
    return Status::OK;
  }

  // 4. Двунаправленный поток
  Status LiveIndicators(ServerContext* ctx, grpc::ServerReaderWriter<IndicatorReply, Quote>* s) override {
    Quote q;
    std::vector<double> p;
    const int n_sma = std::stoi(env("SMA", "6")), n_rsi = std::stoi(env("RSI", "9"));
    while (s->Read(&q)) {
      p.push_back(q.price_cents() / 100.0);
      IndicatorReply r;
      r.set_symbol(q.symbol()); r.set_count(static_cast<int>(p.size())); r.set_last(p.back());
      if (static_cast<int>(p.size()) >= n_sma) r.set_sma(quant::sma(p, n_sma).back());
      if (static_cast<int>(p.size()) > n_rsi) r.set_rsi(quant::rsi(p, n_rsi));
      if (!s->Write(r)) return Status(StatusCode::CANCELLED, "поток закрыт");
    }
    if (ctx->IsCancelled()) return Status(StatusCode::CANCELLED, "поток закрыт");
    return Status::OK;
  }

 private:
  std::string symbol_;
  unsigned long long seed_;
  long long base_, step_, interval_;
};

int main() {
  const std::string addr = "0.0.0.0:" + env("PORT", "50051");
  QuoteServiceImpl service;
  grpc::ServerBuilder builder;
  builder.AddListeningPort(addr, grpc::InsecureServerCredentials());
  builder.RegisterService(&service);
  std::unique_ptr<grpc::Server> server(builder.BuildAndStart());
  if (!server) return 1;
  std::printf("quote-server слушает %s\n", addr.c_str());
  std::fflush(stdout);
  server->Wait();
  return 0;
}
