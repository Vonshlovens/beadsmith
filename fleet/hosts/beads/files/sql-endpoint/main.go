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

func main() {
	tag := credential("client-tag")
	if !strings.HasPrefix(tag, "tag:") {
		log.Fatal("expected a client tag")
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
		go forward(c, client, tag)
	}
}

func forward(c net.Conn, client *local.Client, tag string) {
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
	ip := destination(peer.Node, tag, addrs)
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

func destination(peer *tailcfg.Node, tag string, addrs []net.Addr) net.IP {
	if peer == nil || !slices.Contains(peer.Tags, tag) {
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
