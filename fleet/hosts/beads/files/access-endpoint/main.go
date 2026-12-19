// Separate node from the SQL endpoint: no host interface, SQL credentials or
// backend selection. The gateway, not this transport, terminates MySQL TLS.
package main

import (
	"context"
	"io"
	"log"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"tailscale.com/client/local"
	"tailscale.com/tailcfg"
	"tailscale.com/tsnet"
)

func credential(name string) string {
	data, err := os.ReadFile(filepath.Join(os.Getenv("CREDENTIALS_DIRECTORY"), "endpoint_"+name))
	if name == "key" && os.IsNotExist(err) {
		return "" // enrolled node resumes from private state
	}
	if err != nil || len(strings.TrimSpace(string(data))) == 0 {
		log.Fatalf("missing endpoint credential: %s", name)
	}
	return strings.TrimSpace(string(data))
}

func main() {
	tags := make(map[string]bool)
	for _, line := range strings.Split(credential("client-tag"), "\n") {
		tag := strings.TrimSpace(line)
		if tailcfg.CheckTag(tag) != nil {
			log.Fatal("expected one client tag per line")
		}
		tags[tag] = true
	}
	serverTag := credential("server-tag")
	if tailcfg.CheckTag(serverTag) != nil {
		log.Fatal("expected one server tag")
	}
	s := &tsnet.Server{
		Dir: os.Getenv("STATE_DIRECTORY"), Hostname: credential("hostname"),
		AuthKey: credential("key"), UserLogf: func(string, ...any) {},
	}
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	status, err := s.Up(ctx)
	if err != nil || status.Self == nil || status.Self.Tags == nil || !slices.Contains(status.Self.Tags.AsSlice(), serverTag) {
		log.Fatal("Agent access endpoint not enrolled with expected tag")
	}
	client, err := s.LocalClient()
	if err != nil {
		log.Fatal(err)
	}
	ln, err := s.Listen("tcp", ":3306")
	if err != nil {
		log.Fatal(err)
	}
	defer ln.Close()
	log.Print("Agent access endpoint ready")
	for {
		c, err := ln.Accept()
		if err != nil {
			log.Fatal(err)
		}
		go forward(c, client, tags)
	}
}

func forward(c net.Conn, client *local.Client, tags map[string]bool) {
	defer c.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	peer, err := client.WhoIs(ctx, c.RemoteAddr().String())
	if err != nil || peer == nil || peer.Node == nil || !slices.ContainsFunc(peer.Node.Tags, func(tag string) bool { return tags[tag] }) {
		return
	}
	gateway, err := (&net.Dialer{}).DialContext(ctx, "tcp4", "127.0.0.1:16306")
	if err != nil {
		return
	}
	defer gateway.Close()
	go func() {
		defer c.Close()
		io.Copy(c, gateway)
	}()
	io.Copy(gateway, c)
}
