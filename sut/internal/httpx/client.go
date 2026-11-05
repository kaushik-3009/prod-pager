package httpx

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/rand/v2"
	"net/http"
	"strconv"
	"time"

	"go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"

	"pager/sut/internal/obs"
)

// ClientConfig controls timeouts and retries for one upstream peer.
type ClientConfig struct {
	Timeout time.Duration  // per attempt
	Retries int            // extra attempts after the first
	Backoff time.Duration  // base for exponential backoff with full jitter; 0 = retry immediately
	RootCAs *x509.CertPool // non-nil: verify TLS against these roots
}

// HTTPError is a non-2xx response after all attempts.
type HTTPError struct {
	Peer   string
	Status int
	Body   []byte
}

func (e *HTTPError) Error() string {
	return fmt.Sprintf("%s returned %d: %s", e.Peer, e.Status, bytes.TrimSpace(e.Body))
}

// Client is an instrumented JSON client for one upstream peer.
type Client struct {
	Peer  string
	Base  string
	cfg   ClientConfig
	hc    *http.Client
	m     *obs.Metrics
	sleep func(context.Context, time.Duration) error
}

// NewClient builds a client whose transport propagates trace context.
func NewClient(peer, base string, cfg ClientConfig, m *obs.Metrics) *Client {
	return &Client{
		Peer: peer, Base: base, cfg: cfg, m: m,
		hc: &http.Client{Transport: otelhttp.NewTransport(&http.Transport{
			MaxIdleConnsPerHost: 32,
			IdleConnTimeout:     30 * time.Second,
			TLSClientConfig:     &tls.Config{RootCAs: cfg.RootCAs, MinVersion: tls.VersionTLS12},
		})},
		sleep: sleepCtx,
	}
}

// Retryable reports whether a failed attempt should be retried: transport
// errors and timeouts, and 502/503/504. Never 4xx or 500 (a 500 usually
// means a deterministic bug; retrying it only multiplies load).
func Retryable(status int, err error) bool {
	if err != nil {
		return !errors.Is(err, context.Canceled)
	}
	return status == http.StatusBadGateway || status == http.StatusServiceUnavailable ||
		status == http.StatusGatewayTimeout
}

// Backoff returns the full-jitter delay before retry number attempt (1-based).
func Backoff(base time.Duration, attempt int, rnd func(int64) int64) time.Duration {
	if base <= 0 {
		return 0
	}
	ceil := base << min(attempt-1, 6)
	return time.Duration(rnd(int64(ceil)) + 1)
}

// Do sends in as JSON (if non-nil) and decodes a 2xx body into out (if non-nil).
func (c *Client) Do(ctx context.Context, method, path string, hdr http.Header, in, out any) error {
	var body []byte
	if in != nil {
		var err error
		if body, err = json.Marshal(in); err != nil {
			return err
		}
	}
	var lastErr error
	for attempt := 0; attempt <= c.cfg.Retries; attempt++ {
		if attempt > 0 {
			c.m.ClientRetries.WithLabelValues(c.Peer).Inc()
			if err := c.sleep(ctx, Backoff(c.cfg.Backoff, attempt, rand.Int64N)); err != nil {
				return err
			}
		}
		status, respBody, err := c.attempt(ctx, method, path, hdr, body)
		if err == nil && status >= 200 && status < 300 {
			if out != nil && len(respBody) > 0 {
				return json.Unmarshal(respBody, out)
			}
			return nil
		}
		if err != nil {
			lastErr = fmt.Errorf("%s %s %s: %w", c.Peer, method, path, err)
		} else {
			lastErr = &HTTPError{Peer: c.Peer, Status: status, Body: respBody}
		}
		if !Retryable(status, err) || ctx.Err() != nil {
			break
		}
	}
	return lastErr
}

func (c *Client) attempt(ctx context.Context, method, path string, hdr http.Header, body []byte) (int, []byte, error) {
	actx, cancel := context.WithTimeout(ctx, c.cfg.Timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(actx, method, c.Base+path, bytes.NewReader(body))
	if err != nil {
		return 0, nil, err
	}
	for k, vs := range hdr {
		for _, v := range vs {
			req.Header.Add(k, v)
		}
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	start := time.Now()
	resp, err := c.hc.Do(req)
	c.m.ClientDuration.WithLabelValues(c.Peer).Observe(time.Since(start).Seconds())
	if err != nil {
		c.m.ClientRequests.WithLabelValues(c.Peer, "error").Inc()
		return 0, nil, err
	}
	defer func() { _ = resp.Body.Close() }()
	b, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	c.m.ClientRequests.WithLabelValues(c.Peer, strconv.Itoa(resp.StatusCode)).Inc()
	return resp.StatusCode, b, err
}

func sleepCtx(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return ctx.Err()
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}
