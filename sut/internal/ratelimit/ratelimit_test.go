package ratelimit

import (
	"testing"
	"time"
)

func TestBucket(t *testing.T) {
	now := time.Unix(0, 0)
	b := New(2, 2)
	b.now = func() time.Time { return now }
	b.last = now
	first, second := b.Allow(), b.Allow()
	if !first || !second {
		t.Fatal("burst of 2 should be allowed")
	}
	if b.Allow() {
		t.Fatal("third request in same instant should be shed")
	}
	now = now.Add(500 * time.Millisecond) // refills 1 token at 2/s
	if !b.Allow() {
		t.Fatal("refilled token should be allowed")
	}
	if b.Allow() {
		t.Fatal("bucket should be empty again")
	}
	now = now.Add(time.Hour)
	n := 0
	for b.Allow() {
		n++
	}
	if n != 2 {
		t.Fatalf("refill must cap at burst=2, got %d", n)
	}
}

func TestUnlimited(t *testing.T) {
	b := New(0, 0)
	for i := 0; i < 1000; i++ {
		if !b.Allow() {
			t.Fatal("rate<=0 must be unlimited")
		}
	}
}
