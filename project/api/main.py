"""HTTPS API for the Monte Carlo engine and versioned PostgreSQL positions."""
from decimal import Decimal
import subprocess

from fastapi import FastAPI, HTTPException, Response
import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="QuantFlow", version="1.0.0")


class RiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(default="GOLF", pattern=r"^[A-Z][A-Z0-9]{0,15}$")
    seed: int = Field(default=1259, strict=True, ge=0, le=2**63 - 1)
    paths: int = Field(default=2_000_000, strict=True, ge=1000, le=2_000_000)
    horizon: int = Field(default=12, strict=True, ge=1, le=60)
    sigma: float = Field(default=0.012, gt=0, le=1)
    threads: int = Field(default=4, strict=True, ge=1, le=32)


class Adjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delta: int = Field(strict=True, ge=-1_000_000, le=1_000_000)
    expected_version: int = Field(strict=True, ge=0, lt=2**63 - 1)


def connect():
    return psycopg.connect(connect_timeout=3, row_factory=dict_row)


def find_calculation(db, params):
    return db.execute("""
        SELECT * FROM risk_runs WHERE
        (symbol, seed, paths, horizon, sigma, threads) = (%s, %s, %s, %s, %s, %s)
        """, params).fetchone()


def calculate(request):
    command = [
        "mc-var", "--seed", str(request.seed), "--paths", str(request.paths),
        "--horizon", str(request.horizon), "--sigma", str(request.sigma),
        "--threads", str(request.threads),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
    except subprocess.TimeoutExpired as error:
        raise HTTPException(504, "Monte Carlo calculation timed out") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise HTTPException(500, "Monte Carlo calculation failed") from error
    stats = dict(pair.split("=", 1) for pair in completed.stdout.split())
    return Decimal(stats["VaR99"]), Decimal(stats["ES99"]), Decimal(stats["total_ms"])


@app.get("/health")
def health():
    try:
        with connect() as db:
            db.execute("SELECT id FROM risk_runs LIMIT 0")
    except psycopg.Error as error:
        raise HTTPException(503, "database unavailable") from error
    return {"status": "ok", "database": "postgresql"}


@app.post("/v1/risk", status_code=201, responses={200: {"description": "Existing result"}})
def create_risk(request: RiskRequest, response: Response):
    params = request.symbol, request.seed, request.paths, request.horizon, request.sigma, request.threads
    with connect() as db:
        row = find_calculation(db, params)
    if row is not None:
        response.status_code = 200
        return row

    metrics = calculate(request)
    with connect() as db:
        row = db.execute("""
            INSERT INTO risk_runs (symbol, seed, paths, horizon, sigma, threads, var99, es99, total_ms)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (symbol, seed, paths, horizon, sigma, threads) DO NOTHING
            RETURNING *
            """, (*params, *metrics)).fetchone()
        if row is None:
            # Другой запрос уже сохранил результат. Новая команда видит его коммит.
            row = find_calculation(db, params)
            response.status_code = 200
    return row


@app.get("/v1/risk/{run_id}")
def get_risk(run_id: int):
    with connect() as db:
        row = db.execute("SELECT * FROM risk_runs WHERE id = %s", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "risk calculation not found")
    return row


@app.get("/v1/positions/{symbol}")
def get_position(symbol: str):
    with connect() as db:
        row = db.execute("SELECT * FROM positions WHERE symbol = %s", (symbol,)).fetchone()
    if row is None:
        raise HTTPException(404, "position not found")
    return row


@app.post("/v1/positions/{symbol}/adjustments")
def adjust_position(symbol: str, adjustment: Adjustment):
    with connect() as db:
        row = db.execute("""
            UPDATE positions
            SET qty = qty + %s, version = version + 1
            WHERE symbol = %s AND version = %s
            RETURNING *
            """, (adjustment.delta, symbol, adjustment.expected_version)).fetchone()
        if row is None:
            current = db.execute("SELECT * FROM positions WHERE symbol = %s", (symbol,)).fetchone()
            if current is None:
                raise HTTPException(404, "position not found")
            raise HTTPException(409, {"error": "version conflict", "current": current})
    return row
