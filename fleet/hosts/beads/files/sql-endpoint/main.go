// Only the userspace tailnet owns a listener. The host keeps its own routes,
// firewall, DNS and SSH identity.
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
		return "" // already enrolled
	}
	if err != nil || len(strings.TrimSpace(string(data))) == 0 {
		log.Fatalf("missing endpoint credential: %s", name)
	}
	return strings.TrimSpace(string(data))
}

func clientTags(value string) map[string]bool {
	tags := make(map[string]bool)
	for _, line := range strings.Split(strings.TrimSpace(value), "\n") {
		tag := strings.TrimSpace(line)
		if tailcfg.CheckTag(tag) != nil {
			return nil
		}
		tags[tag] = true
	}
	return tags
}

func main() {
	tags := clientTags(credential("client-tag"))
	if tags == nil {
		log.Fatal("expected one client tag per line")
	}
	s := &tsnet.Server{
		Dir: os.Getenv("STATE_DIRECTORY"), Hostname: credential("hostname"),
		AuthKey: credential("key"), UserLogf: func(string, ...any) {},
	}
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	status, err := s.Up(ctx)
	if err != nil || status.Self == nil || status.Self.Tags == nil || !slices.Contains(status.Self.Tags.AsSlice(), credential("server-tag")) {
		log.Fatal("SQL endpoint not enrolled with expected tag")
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
	log.Print("SQL endpoint ready")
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
	if err != nil || peer == nil {
		return
	}
	iface, err := net.InterfaceByName("tailscale0")
	if err != nil {
		return
	}
	addrs, err := iface.Addrs()
	if err != nil {
		return
	}
	ip := destination(peer.Node, tags, addrs)
	if ip == nil {
		return
	}
	d := net.Dialer{LocalAddr: &net.TCPAddr{IP: ip}}
	db, err := d.DialContext(ctx, "tcp4", net.JoinHostPort(ip.String(), "3306"))
	if err != nil {
		return
	}
	defer db.Close()
	go func() {
		defer c.Close()
		io.Copy(c, db)
	}()
	io.Copy(db, c)
}

func destination(peer *tailcfg.Node, tags map[string]bool, addrs []net.Addr) net.IP {
	if peer == nil || !slices.ContainsFunc(peer.Tags, func(tag string) bool { return tags[tag] }) {
		return nil
	}
	// A loopback proxy would let remote clients attempt root@localhost.
	for _, addr := range addrs {
		if a, ok := addr.(*net.IPNet); ok && a.IP.To4() != nil && a.IP.IsGlobalUnicast() {
			return a.IP
		}
	}
	return nil
}
