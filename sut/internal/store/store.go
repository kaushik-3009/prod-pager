// Package store opens instrumented Postgres and Redis clients.
package store

import (
	"context"
	"fmt"
	"time"

	"github.com/exaring/otelpgx"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/redis/go-redis/extra/redisotel/v9"
	"github.com/redis/go-redis/v9"
)

// OpenPostgres opens a traced pool and registers pool-saturation metrics.
func OpenPostgres(ctx context.Context, url string, maxConns int32, reg prometheus.Registerer) (*pgxpool.Pool, error) {
	cfg, err := pgxpool.ParseConfig(url)
	if err != nil {
		return nil, fmt.Errorf("parse DATABASE_URL: %w", err)
	}
	cfg.MaxConns = maxConns
	// Recycle connections periodically (as poolers do to rebalance after
	// failover). It also means a DB-side connection shortage reaches
	// steady-state pools within minutes rather than hours.
	cfg.MaxConnLifetime = 2 * time.Minute
	cfg.MaxConnLifetimeJitter = 30 * time.Second
	cfg.ConnConfig.Tracer = otelpgx.NewTracer()
	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		return nil, err
	}
	pctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if err := pool.Ping(pctx); err != nil {
		pool.Close()
		return nil, fmt.Errorf("ping postgres: %w", err)
	}
	if err := reg.Register(&poolCollector{pool: pool}); err != nil {
		pool.Close()
		return nil, err
	}
	return pool, nil
}

// OpenRedis returns a traced Redis client.
func OpenRedis(addr string) (*redis.Client, error) {
	rdb := redis.NewClient(&redis.Options{
		Addr:         addr,
		DialTimeout:  2 * time.Second,
		ReadTimeout:  2 * time.Second,
		WriteTimeout: 2 * time.Second,
		PoolSize:     16,
	})
	if err := redisotel.InstrumentTracing(rdb); err != nil {
		return nil, err
	}
	return rdb, nil
}

var (
	descAcquired  = prometheus.NewDesc("db_pool_acquired_conns", "Connections currently checked out.", nil, nil)
	descIdle      = prometheus.NewDesc("db_pool_idle_conns", "Idle connections.", nil, nil)
	descTotal     = prometheus.NewDesc("db_pool_total_conns", "Open connections.", nil, nil)
	descMax       = prometheus.NewDesc("db_pool_max_conns", "Configured pool size.", nil, nil)
	descAcqCount  = prometheus.NewDesc("db_pool_acquire_total", "Successful acquires.", nil, nil)
	descEmptyAcq  = prometheus.NewDesc("db_pool_empty_acquire_total", "Acquires that had to wait because the pool was empty.", nil, nil)
	descAcqWait   = prometheus.NewDesc("db_pool_acquire_wait_seconds_total", "Total time spent waiting to acquire.", nil, nil)
	descCancelAcq = prometheus.NewDesc("db_pool_canceled_acquire_total", "Acquires canceled by context (timeouts while waiting).", nil, nil)
)

// poolCollector exports pgxpool.Stat on each scrape.
type poolCollector struct{ pool *pgxpool.Pool }

func (c *poolCollector) Describe(ch chan<- *prometheus.Desc) {
	for _, d := range []*prometheus.Desc{descAcquired, descIdle, descTotal, descMax, descAcqCount, descEmptyAcq, descAcqWait, descCancelAcq} {
		ch <- d
	}
}

func (c *poolCollector) Collect(ch chan<- prometheus.Metric) {
	s := c.pool.Stat()
	g := func(d *prometheus.Desc, v float64) { ch <- prometheus.MustNewConstMetric(d, prometheus.GaugeValue, v) }
	ct := func(d *prometheus.Desc, v float64) {
		ch <- prometheus.MustNewConstMetric(d, prometheus.CounterValue, v)
	}
	g(descAcquired, float64(s.AcquiredConns()))
	g(descIdle, float64(s.IdleConns()))
	g(descTotal, float64(s.TotalConns()))
	g(descMax, float64(s.MaxConns()))
	ct(descAcqCount, float64(s.AcquireCount()))
	ct(descEmptyAcq, float64(s.EmptyAcquireCount()))
	ct(descAcqWait, s.AcquireDuration().Seconds())
	ct(descCancelAcq, float64(s.CanceledAcquireCount()))
}
