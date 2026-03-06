// Telemetry Bouncer - Go Agent
// Your telemetry gets bounced at the door. Only the good shit makes it through.
package main

import (
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"sync/atomic"
	"time"
)

// Stats tracks bouncer decisions
type Stats struct {
	Total    uint64 `json:"total"`
	Bounced  uint64 `json:"bounced"`
	Allowed  uint64 `json:"allowed"`
	Buffered uint64 `json:"buffered"`
}

var stats Stats

// BounceRequest represents incoming telemetry to evaluate
type BounceRequest struct {
	Entry string `json:"entry"`
	Level string `json:"level,omitempty"`
}

// BounceResponse is the decision from the bouncer
type BounceResponse struct {
	Decision string  `json:"decision"`
	Reason   string  `json:"reason,omitempty"`
	Savings  float64 `json:"savings_percent"`
}

// HealthResponse for the health check endpoint
type HealthResponse struct {
	Status  string `json:"status"`
	Version string `json:"version"`
	Uptime  string `json:"uptime"`
}

var startTime = time.Now()

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	resp := HealthResponse{
		Status:  "bouncing",
		Version: "0.1.0",
		Uptime:  time.Since(startTime).Round(time.Second).String(),
	}

	json.NewEncoder(w).Encode(resp)
}

func bounceHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	if r.Method != http.MethodPost {
		// For GET requests, return current stats and a yes decision (demo mode)
		atomic.AddUint64(&stats.Total, 1)
		atomic.AddUint64(&stats.Allowed, 1)

		resp := BounceResponse{
			Decision: "yes",
			Reason:   "demo mode - GET request",
			Savings:  calculateSavings(),
		}
		json.NewEncoder(w).Encode(resp)
		return
	}

	// Parse the incoming request
	var req BounceRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, `{"error": "invalid json"}`, http.StatusBadRequest)
		return
	}

	// Make bounce decision
	decision, reason := decide(req.Entry, req.Level)

	// Update stats
	atomic.AddUint64(&stats.Total, 1)
	switch decision {
	case "BOUNCE":
		atomic.AddUint64(&stats.Bounced, 1)
	case "ALLOW":
		atomic.AddUint64(&stats.Allowed, 1)
	default:
		atomic.AddUint64(&stats.Buffered, 1)
	}

	resp := BounceResponse{
		Decision: decision,
		Reason:   reason,
		Savings:  calculateSavings(),
	}

	json.NewEncoder(w).Encode(resp)
}

func statsHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	response := map[string]interface{}{
		"stats":           stats,
		"savings_percent": calculateSavings(),
	}

	json.NewEncoder(w).Encode(response)
}

func decide(entry string, level string) (string, string) {
	// VIP list - always allow
	vipPatterns := []string{"ERROR", "FATAL", "panic", "exception", "crash"}
	for _, pattern := range vipPatterns {
		if contains(entry, pattern) {
			return "ALLOW", "matches VIP pattern: " + pattern
		}
	}

	// Noise gate - always bounce
	noisePatterns := []string{"healthcheck", "health check", "kube-probe", "favicon", "OPTIONS /"}
	for _, pattern := range noisePatterns {
		if contains(entry, pattern) {
			return "BOUNCE", "matches noise pattern: " + pattern
		}
	}

	// Level-based filtering
	if level == "DEBUG" || level == "TRACE" {
		return "BOUNCE", "debug/trace level filtered"
	}

	// Default: allow (in production, this would call LLM)
	return "ALLOW", "no rule matched"
}

func contains(s, substr string) bool {
	return len(s) >= len(substr) && (s == substr || len(s) > 0 && containsIgnoreCase(s, substr))
}

func containsIgnoreCase(s, substr string) bool {
	s, substr = toLower(s), toLower(substr)
	for i := 0; i <= len(s)-len(substr); i++ {
		if s[i:i+len(substr)] == substr {
			return true
		}
	}
	return false
}

func toLower(s string) string {
	b := make([]byte, len(s))
	for i := range s {
		c := s[i]
		if c >= 'A' && c <= 'Z' {
			c += 'a' - 'A'
		}
		b[i] = c
	}
	return string(b)
}

func calculateSavings() float64 {
	total := atomic.LoadUint64(&stats.Total)
	if total == 0 {
		return 0.0
	}
	bounced := atomic.LoadUint64(&stats.Bounced)
	return (float64(bounced) / float64(total)) * 100
}

func main() {
	fmt.Println("==================================================")
	fmt.Println("  TELEMETRY BOUNCER - Go Agent")
	fmt.Println("  Your telemetry gets bounced at the door.")
	fmt.Println("==================================================")
	fmt.Println()

	http.HandleFunc("/health", healthHandler)
	http.HandleFunc("/bounce", bounceHandler)
	http.HandleFunc("/stats", statsHandler)

	addr := ":8080"
	fmt.Printf("Bouncer listening on %s\n", addr)
	fmt.Println("Endpoints:")
	fmt.Println("  GET  /health - Health check")
	fmt.Println("  POST /bounce - Evaluate telemetry (JSON body: {\"entry\": \"...\", \"level\": \"...\"})")
	fmt.Println("  GET  /stats  - Get current stats")
	fmt.Println()
	fmt.Println("Built fast. Built mean. Only the good shit gets through.")
	fmt.Println()

	log.Fatal(http.ListenAndServe(addr, nil))
}
