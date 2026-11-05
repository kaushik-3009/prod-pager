package config

import (
	"strings"
	"testing"
	"time"
)

func env(m map[string]string) func(string) string { return func(k string) string { return m[k] } }

func TestLoadDefaults(t *testing.T) {
	c, err := LoadFrom(env(map[string]string{"ROLE": "gateway"}))
	if err != nil {
		t.Fatal(err)
	}
	if c.Port != 8080 || c.ClientTimeout != 2*time.Second || c.ClientRetries != 1 || c.DBMaxConns != 8 {
		t.Errorf("unexpected defaults: %+v", c)
	}
}

func TestLoadRejectsBadValues(t *testing.T) {
	cases := map[string]map[string]string{
		"unknown role":      {"ROLE": "billing"},
		"db role no url":    {"ROLE": "orders"},
		"bad int":           {"ROLE": "gateway", "CLIENT_RETRIES": "many"},
		"too many retries":  {"ROLE": "gateway", "CLIENT_RETRIES": "50"},
		"pool out of range": {"ROLE": "gateway", "DB_MAX_CONNS": "0"},
	}
	for name, e := range cases {
		if _, err := LoadFrom(env(e)); err == nil {
			t.Errorf("%s: expected error", name)
		}
	}
}

func TestLoadReportsAllErrors(t *testing.T) {
	_, err := LoadFrom(env(map[string]string{"ROLE": "nope", "CLIENT_RETRIES": "x"}))
	if err == nil || !strings.Contains(err.Error(), "ROLE") || !strings.Contains(err.Error(), "CLIENT_RETRIES") {
		t.Errorf("want both errors reported, got %v", err)
	}
}
