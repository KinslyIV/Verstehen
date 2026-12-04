package main

import (
	"bufio"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"
)

type portHandshake struct {
	Port int `json:"port"`
}

type BackendService struct {
	mu           sync.Mutex
	cmd          *exec.Cmd
	port         int
	desktopToken string
	bootToken    string
	startTime    time.Time
}

func newBackendService() *BackendService {
	return &BackendService{startTime: time.Now()}
}

func randomHex(bytes int) (string, error) {
	buf := make([]byte, bytes)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}

func findRepoRoot() (string, error) {
	if env := strings.TrimSpace(os.Getenv("VERSTEHEN_REPO_ROOT")); env != "" {
		return env, nil
	}
	candidates := []string{}
	if cwd, err := os.Getwd(); err == nil {
		candidates = append(candidates, cwd)
	}
	if exe, err := os.Executable(); err == nil {
		candidates = append(candidates, filepath.Dir(exe))
	}
	for _, start := range candidates {
		dir := start
		for {
			script := filepath.Join(dir, "experiments", "wails", "run_backend.py")
			if _, err := os.Stat(script); err == nil {
				return dir, nil
			}
			parent := filepath.Dir(dir)
			if parent == dir {
				break
			}
			dir = parent
		}
	}
	return "", errors.New("could not find Verstehen repo root; run from the repo or set VERSTEHEN_REPO_ROOT")
}

func (b *BackendService) Start(ctx context.Context, pickerSocket string) error {
	desktopToken, err := randomHex(32)
	if err != nil {
		return err
	}
	bootToken, err := randomHex(32)
	if err != nil {
		return err
	}

	var cmd *exec.Cmd
	if custom := strings.TrimSpace(os.Getenv("VERSTEHEN_BACKEND_CMD")); custom != "" {
		parts := strings.Fields(custom)
		cmd = exec.Command(parts[0], parts[1:]...)
	} else {
		root, err := findRepoRoot()
		if err != nil {
			return err
		}
		backendDir := filepath.Join(root, "backend")
		runner := filepath.Join(root, "experiments", "wails", "run_backend.py")
		cmd = exec.Command("uv", "run", "--project", backendDir, "python", runner)
		cmd.Dir = root
	}

	cmd.Env = append(
		os.Environ(),
		"VERSTEHEN_WAILS_TOKEN="+desktopToken,
		"VERSTEHEN_WAILS_BOOT="+bootToken,
		"VERSTEHEN_WAILS_PICKER_SOCKET="+pickerSocket,
	)
	cmd.Stderr = os.Stderr
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGTERM}

	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return fmt.Errorf("backend stdout pipe: %w", err)
	}
	if err := cmd.Start(); err != nil {
		return fmt.Errorf("start backend: %w", err)
	}

	b.mu.Lock()
	b.cmd = cmd
	b.desktopToken = desktopToken
	b.bootToken = bootToken
	b.mu.Unlock()

	port, err := readPortHandshake(ctx, stdout, 30*time.Second)
	if err != nil {
		b.Stop()
		return err
	}
	go io.Copy(io.Discard, stdout)

	if err := waitUntilHealthy(ctx, port, desktopToken, 30*time.Second); err != nil {
		b.Stop()
		return err
	}

	b.mu.Lock()
	b.port = port
	b.mu.Unlock()

	log.Printf("wails-experiment: backend healthy on 127.0.0.1:%d in %dms", port, time.Since(b.startTime).Milliseconds())
	return nil
}

func readPortHandshake(ctx context.Context, r io.Reader, timeout time.Duration) (int, error) {
	type result struct {
		port int
		err  error
	}
	ch := make(chan result, 1)
	go func() {
		scanner := bufio.NewScanner(r)
		for scanner.Scan() {
			line := strings.TrimSpace(scanner.Text())
			if !strings.HasPrefix(line, "{") {
				continue
			}
			var h portHandshake
			if err := json.Unmarshal([]byte(line), &h); err == nil && h.Port > 0 {
				ch <- result{port: h.Port}
				return
			}
		}
		if err := scanner.Err(); err != nil {
			ch <- result{err: fmt.Errorf("reading backend handshake: %w", err)}
			return
		}
		ch <- result{err: errors.New("backend exited before announcing its port")}
	}()

	timer := time.NewTimer(timeout)
	defer timer.Stop()
	select {
	case res := <-ch:
		return res.port, res.err
	case <-timer.C:
		return 0, fmt.Errorf("backend did not announce its port within %s", timeout)
	case <-ctx.Done():
		return 0, ctx.Err()
	}
}

func waitUntilHealthy(ctx context.Context, port int, token string, timeout time.Duration) error {
	client := &http.Client{Timeout: time.Second}
	url := fmt.Sprintf("http://127.0.0.1:%d/api/health", port)
	deadline := time.Now().Add(timeout)

	for time.Now().Before(deadline) {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
		if err != nil {
			return err
		}
		req.Header.Set("Cookie", "verstehen_token="+token)
		resp, err := client.Do(req)
		if err == nil {
			resp.Body.Close()
			if resp.StatusCode == http.StatusOK {
				return nil
			}
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(100 * time.Millisecond):
		}
	}
	return fmt.Errorf("backend /api/health did not answer 200 within %s", timeout)
}

func (b *BackendService) BootURL() string {
	b.mu.Lock()
	defer b.mu.Unlock()
	return fmt.Sprintf("http://127.0.0.1:%d/_wails/boot?t=%s", b.port, b.bootToken)
}

func (b *BackendService) Stop() {
	b.mu.Lock()
	cmd := b.cmd
	b.cmd = nil
	b.mu.Unlock()
	if cmd == nil || cmd.Process == nil {
		return
	}
	_ = cmd.Process.Signal(syscall.SIGTERM)
	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		_ = cmd.Process.Kill()
		<-done
	}
}

func main() {
	if err := run(); err != nil {
		log.Fatalf("wails-experiment: %v", err)
	}
}

func run() error {
	pickerDir, err := os.MkdirTemp("", "verstehen-picker-")
	if err != nil {
		return err
	}
	defer os.Remove(pickerDir)

	pickerSocket := filepath.Join(pickerDir, "picker.sock")
	listener, err := net.Listen("unix", pickerSocket)
	if err != nil {
		return err
	}
	defer listener.Close()

	backend := newBackendService()
	if err := backend.Start(context.Background(), pickerSocket); err != nil {
		return err
	}
	defer backend.Stop()

	pickerServer := &http.Server{ReadHeaderTimeout: time.Second}
	defer pickerServer.Close()
	app := application.New(application.Options{
		Name:        "Verstehen (Wails v3)",
		Description: "Experimental Wails v3 + WebKitGTK 6.0 shell for Verstehen",
		OnShutdown: func() {
			_ = pickerServer.Close()
			backend.Stop()
		},
	})

	window := app.Window.NewWithOptions(application.WebviewWindowOptions{
		Name:             "main",
		Title:            "Verstehen (Wails v3)",
		Width:            1280,
		Height:           860,
		BackgroundColour: application.NewRGB(15, 15, 16),
		URL:              backend.BootURL(),
		DevToolsEnabled:  os.Getenv("VERSTEHEN_DEVTOOLS") == "1",
	})

	shellRoutes := http.NewServeMux()
	shellRoutes.Handle("/", nativePickers(app, window))
	shellRoutes.HandleFunc("POST /demo", demoHandler(nativeDemoRunner(window)))
	pickerServer.Handler = shellRoutes
	go func() {
		if err := pickerServer.Serve(listener); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Printf("native picker service: %v", err)
		}
	}()
	return app.Run()
}
