// Package flags polls feature flags from ops.flags. Flag reads are local and
// lock-free; a failed poll keeps the last known values (fail static).
package flags

import (
	"context"
	"log/slog"
	"sync/atomic"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

// Flag names used by services.
const (
	NewPricing       = "new_pricing"
	PaymentsFallback = "payments_fallback_provider"
	Coalescing       = "inventory_request_coalescing"
)

// Store holds the latest flag snapshot.
type Store struct {
	v atomic.Pointer[map[string]bool]
}

// New returns an empty store (all flags off).
func New() *Store {
	s := &Store{}
	m := map[string]bool{}
	s.v.Store(&m)
	return s
}

// Enabled reports whether the flag is on in the latest snapshot.
func (s *Store) Enabled(name string) bool { return (*s.v.Load())[name] }

// Set replaces the snapshot (used by the poller and tests).
func (s *Store) Set(m map[string]bool) { s.v.Store(&m) }

// Poll refreshes from Postgres every interval until ctx is done.
func (s *Store) Poll(ctx context.Context, db *pgxpool.Pool, every time.Duration) {
	load := func() {
		qctx, cancel := context.WithTimeout(ctx, 2*time.Second)
		defer cancel()
		rows, err := db.Query(qctx, `SELECT name, enabled FROM ops.flags`)
		if err != nil {
			slog.WarnContext(ctx, "flag refresh failed; keeping last values", "error", err.Error())
			return
		}
		defer rows.Close()
		m := map[string]bool{}
		for rows.Next() {
			var n string
			var e bool
			if err := rows.Scan(&n, &e); err != nil {
				return
			}
			m[n] = e
		}
		if rows.Err() == nil {
			s.Set(m)
		}
	}
	load()
	t := time.NewTicker(every)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			load()
		}
	}
}
