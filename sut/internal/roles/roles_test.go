package roles

import (
	"testing"

	"pager/sut/internal/config"
	"pager/sut/internal/flags"
)

func TestParseOrderEvent(t *testing.T) {
	good := map[string]any{"type": "order.placed", "order_id": "42", "user_id": "7", "traceparent": "x"}
	ev, err := parseOrderEvent(good)
	if err != nil || ev.OrderID != 42 || ev.UserID != 7 {
		t.Fatalf("got %+v, %v", ev, err)
	}
	bad := []map[string]any{
		{"type": "order.cancelled", "order_id": "1", "user_id": "1"},
		{"type": "order.placed", "user_id": "1"},
		{"type": "order.placed", "order_id": "abc", "user_id": "1"},
		{},
	}
	for _, b := range bad {
		if _, err := parseOrderEvent(b); err == nil {
			t.Errorf("expected error for %v", b)
		}
	}
}

// The seed SQL computes encode(sha256(convert_to(email || ':password', 'UTF8')), 'hex').
// Vector from: printf 'user1@example.test:password' | shasum -a 256
func TestPasswordHashMatchesSeedFormula(t *testing.T) {
	const want = "cb0eaedc5c7b0fdc0218f3731664e89f434472a16e68c1ddeb7b0fae10cd7288"
	if got := PasswordHash("user1@example.test", "password"); got != want {
		t.Fatalf("PasswordHash = %s, want %s", got, want)
	}
}

func TestParseOrderEventItems(t *testing.T) {
	ev, err := parseOrderEvent(map[string]any{"type": "order.placed", "order_id": "1", "user_id": "2",
		"items": `[{"sku":"SKU-1","qty":2}]`})
	if err != nil || !ev.HasItems || len(ev.Items) != 1 || ev.Items[0].SKU != "SKU-1" {
		t.Fatalf("got %+v, %v", ev, err)
	}
	// The poison message: syntactically valid but empty. Parsing succeeds;
	// the handler's items[0] access is what crashes (the injected defect).
	ev, err = parseOrderEvent(map[string]any{"type": "order.placed", "order_id": "1", "user_id": "2", "items": `[]`})
	if err != nil || !ev.HasItems || len(ev.Items) != 0 {
		t.Fatalf("got %+v, %v", ev, err)
	}
	if _, err := parseOrderEvent(map[string]any{"type": "order.placed", "order_id": "1", "user_id": "2", "items": `{`}); err == nil {
		t.Fatal("malformed items JSON must be rejected")
	}
}

func TestPriceOrder(t *testing.T) {
	fl := flags.New()
	good := config.Config{Role: "orders", Version: "v1.0.0"}
	bad := config.Config{Role: "orders", Version: "v1.4.0"}
	if got, err := priceOrder(good, fl, 3, 2, 500); err != nil || got != 1000 {
		t.Fatalf("baseline: %d %v", got, err)
	}
	if _, err := priceOrder(bad, fl, 3, 2, 500); err == nil {
		t.Fatal("v1.4.0 must fail multi-qty orders")
	}
	if _, err := priceOrder(bad, fl, 3, 1, 500); err != nil {
		t.Fatal("v1.4.0 must still price single-qty orders")
	}
	fl.Set(map[string]bool{flags.NewPricing: true})
	if _, err := priceOrder(good, fl, 8, 1, 500); err == nil {
		t.Fatal("new_pricing must fail products without a tier rule")
	}
	if _, err := priceOrder(good, fl, 9, 1, 500); err != nil {
		t.Fatal("new_pricing must not affect other products")
	}
}

func TestSpoolWriter(t *testing.T) {
	dir := t.TempDir()
	s := &spoolWriter{dir: dir}
	if err := s.write("1-0", orderEvent{OrderID: 5, UserID: 6}); err != nil {
		t.Fatal(err)
	}
	if err := (&spoolWriter{dir: dir + "/missing"}).write("1-0", orderEvent{}); err == nil {
		t.Fatal("unwritable spool must return an error (message stays pending)")
	}
	if err := (&spoolWriter{}).write("1-0", orderEvent{}); err != nil {
		t.Fatal("disabled spool must be a no-op")
	}
}
