// Package config loads service configuration from environment variables.
// Every knob a fault might change (timeouts, retries, pool sizes, latencies)
// lives here so that a "config deploy" is just an env change recorded in the
// deploy ledger.
package config

import (
	"fmt"
	"os"
	"strconv"
	"time"
)

// Roles is the closed set of services this binary can run as.
var Roles = []string{
	"gateway", "auth", "orders", "inventory", "payments",
	"notifications", "worker", "provider", "alertsink",
}

// Config is the full runtime configuration for one service process.
type Config struct {
	Role    string
	Name    string // service identity in telemetry; defaults to Role
	Version string
	Port    int

	DatabaseURL string
	DBMaxConns  int32
	RedisAddr   string

	AuthURL          string
	OrdersURL        string
	InventoryURL     string
	PaymentsURL      string
	NotificationsURL string
	ProviderURL      string

	ClientTimeout time.Duration
	ClientRetries int
	ClientBackoff time.Duration

	ProviderLatency time.Duration
	CacheTTL        time.Duration
	LogLevel        string

	// gateway
	RateLimitRPS int // 0 = unlimited; >0 sheds excess load with 503
	// payments
	ProviderFallbackURL string
	ProviderCAFile      string // trust this CA for the provider's TLS endpoint
	// provider
	TLSCertDir  string // serve TLS on TLSPort with tls.crt/tls.key from here (hot-reloaded)
	TLSPort     int
	ControlPort int // 0 = disabled; runtime knobs for the fake third party
	// worker
	SpoolDir string // audit spool; "" = disabled
}

// Load reads configuration from the environment and validates it.
func Load() (Config, error) {
	return LoadFrom(os.Getenv)
}

// LoadFrom reads configuration using the given lookup (injectable for tests).
func LoadFrom(get func(string) string) (Config, error) {
	var errs []error
	str := func(k, def string) string {
		if v := get(k); v != "" {
			return v
		}
		return def
	}
	num := func(k string, def int) int {
		v := get(k)
		if v == "" {
			return def
		}
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 {
			errs = append(errs, fmt.Errorf("%s: want non-negative integer, got %q", k, v))
			return def
		}
		return n
	}
	ms := func(k string, def int) time.Duration { return time.Duration(num(k, def)) * time.Millisecond }

	c := Config{
		Role:             get("ROLE"),
		Name:             str("SERVICE_NAME", get("ROLE")),
		Version:          str("SERVICE_VERSION", "dev"),
		Port:             num("PORT", 8080),
		DatabaseURL:      get("DATABASE_URL"),
		DBMaxConns:       int32(num("DB_MAX_CONNS", 8)), //nolint:gosec // bounded by validation below
		RedisAddr:        str("REDIS_ADDR", "redis:6379"),
		AuthURL:          str("AUTH_URL", "http://auth:8080"),
		OrdersURL:        str("ORDERS_URL", "http://orders:8080"),
		InventoryURL:     str("INVENTORY_URL", "http://inventory:8080"),
		PaymentsURL:      str("PAYMENTS_URL", "http://payments:8080"),
		NotificationsURL: str("NOTIFICATIONS_URL", "http://notifications:8080"),
		ProviderURL:      str("PROVIDER_URL", "http://provider:8080"),
		ClientTimeout:    ms("CLIENT_TIMEOUT_MS", 2000),
		ClientRetries:    num("CLIENT_RETRIES", 1),
		ClientBackoff:    ms("CLIENT_BACKOFF_MS", 50),
		ProviderLatency:  ms("PROVIDER_LATENCY_MS", 40),
		CacheTTL:         ms("CACHE_TTL_MS", 10000),
		LogLevel:         str("LOG_LEVEL", "info"),

		RateLimitRPS:        num("RATE_LIMIT_RPS", 0),
		ProviderFallbackURL: str("PROVIDER_FALLBACK_URL", "http://provider-b:8080"),
		ProviderCAFile:      get("PROVIDER_CA_FILE"),
		TLSCertDir:          get("TLS_CERT_DIR"),
		TLSPort:             num("TLS_PORT", 8443),
		ControlPort:         num("CONTROL_PORT", 0),
		SpoolDir:            get("SPOOL_DIR"),
	}

	if !validRole(c.Role) {
		errs = append(errs, fmt.Errorf("ROLE: unknown role %q (want one of %v)", c.Role, Roles))
	}
	if c.DBMaxConns < 1 || c.DBMaxConns > 100 {
		errs = append(errs, fmt.Errorf("DB_MAX_CONNS: want 1..100, got %d", c.DBMaxConns))
	}
	if c.ClientRetries > 10 {
		errs = append(errs, fmt.Errorf("CLIENT_RETRIES: want <=10, got %d", c.ClientRetries))
	}
	if needsDB(c.Role) && c.DatabaseURL == "" {
		errs = append(errs, fmt.Errorf("DATABASE_URL: required for role %s", c.Role))
	}
	if len(errs) > 0 {
		return c, fmt.Errorf("invalid config: %v", errs)
	}
	return c, nil
}

func validRole(r string) bool {
	for _, x := range Roles {
		if x == r {
			return true
		}
	}
	return false
}

func needsDB(role string) bool {
	switch role {
	case "auth", "orders", "inventory", "payments":
		return true
	}
	return false
}
