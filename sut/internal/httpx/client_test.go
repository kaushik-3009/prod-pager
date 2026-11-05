package httpx

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"github.com/prometheus/client_golang/prometheus/testutil"

	"pager/sut/internal/obs"
)

func newTestClient(t *testing.T, h http.HandlerFunc, cfg ClientConfig) (*Client, *obs.Metrics) {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	m := obs.NewMetrics("test", "t")
	c := NewClient("peer", srv.URL, cfg, m)
	c.sleep = func(context.Context, time.Duration) error { return nil }
	return c, m
}

func TestRetryable(t *testing.T) {
	cases := []struct {
		status int
		err    error
		want   bool
	}{
		{502, nil, true}, {503, nil, true}, {504, nil, true},
		{500, nil, false}, {404, nil, false}, {409, nil, false},
		{0, errors.New("dial tcp: refused"), true},
		{0, context.DeadlineExceeded, true},
		{0, context.Canceled, false},
	}
	for _, c := range cases {
		if got := Retryable(c.status, c.err); got != c.want {
			t.Errorf("Retryable(%d, %v) = %v, want %v", c.status, c.err, got, c.want)
		}
	}
}

func TestBackoffFullJitterBoundsAndCap(t *testing.T) {
	maxRnd := func(n int64) int64 { return n - 1 }
	base := 10 * time.Millisecond
	if got := Backoff(base, 1, maxRnd); got != base {
		t.Errorf("attempt 1 upper bound = %v, want %v", got, base)
	}
	if got := Backoff(base, 3, maxRnd); got != 4*base {
		t.Errorf("attempt 3 upper bound = %v, want %v", got, 4*base)
	}
	if got := Backoff(base, 50, maxRnd); got != 64*base {
		t.Errorf("attempt 50 should cap at 64x base, got %v", got)
	}
	if got := Backoff(0, 3, maxRnd); got != 0 {
		t.Errorf("zero base should mean no delay, got %v", got)
	}
}

func TestDoRetriesOn503ThenSucceeds(t *testing.T) {
	var calls atomic.Int32
	c, m := newTestClient(t, func(w http.ResponseWriter, _ *http.Request) {
		if calls.Add(1) < 3 {
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		_, _ = w.Write([]byte(`{"ok":true}`))
	}, ClientConfig{Timeout: time.Second, Retries: 2})

	var out struct{ OK bool }
	if err := c.Do(context.Background(), http.MethodGet, "/", nil, nil, &out); err != nil {
		t.Fatalf("Do: %v", err)
	}
	if !out.OK || calls.Load() != 3 {
		t.Fatalf("out=%v calls=%d, want ok and 3 calls", out, calls.Load())
	}
	if got := testutil.ToFloat64(m.ClientRetries.WithLabelValues("peer")); got != 2 {
		t.Errorf("retries metric = %v, want 2", got)
	}
	if got := testutil.ToFloat64(m.ClientRequests.WithLabelValues("peer", "503")); got != 2 {
		t.Errorf("503 attempts metric = %v, want 2", got)
	}
}

func TestDoDoesNotRetry500Or4xx(t *testing.T) {
	for _, status := range []int{500, 409} {
		var calls atomic.Int32
		c, _ := newTestClient(t, func(w http.ResponseWriter, _ *http.Request) {
			calls.Add(1)
			w.WriteHeader(status)
			_, _ = w.Write([]byte(`{"error":"x"}`))
		}, ClientConfig{Timeout: time.Second, Retries: 3})
		err := c.Do(context.Background(), http.MethodPost, "/", nil, map[string]int{"a": 1}, nil)
		var he *HTTPError
		if !errors.As(err, &he) || he.Status != status {
			t.Fatalf("status %d: err = %v, want HTTPError", status, err)
		}
		if calls.Load() != 1 {
			t.Errorf("status %d: calls = %d, want 1", status, calls.Load())
		}
	}
}

func TestDoPerAttemptTimeout(t *testing.T) {
	var calls atomic.Int32
	c, m := newTestClient(t, func(_ http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		<-r.Context().Done()
	}, ClientConfig{Timeout: 20 * time.Millisecond, Retries: 1})
	err := c.Do(context.Background(), http.MethodGet, "/", nil, nil, nil)
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("err = %v, want deadline exceeded", err)
	}
	if calls.Load() != 2 {
		t.Errorf("calls = %d, want 2 (timeouts are retryable)", calls.Load())
	}
	if got := testutil.ToFloat64(m.ClientRequests.WithLabelValues("peer", "error")); got != 2 {
		t.Errorf("error attempts metric = %v, want 2", got)
	}
}
