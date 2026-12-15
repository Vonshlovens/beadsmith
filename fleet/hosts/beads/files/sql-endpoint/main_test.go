package main

import (
	"net"
	"testing"

	"tailscale.com/tailcfg"
)

func TestDestination(t *testing.T) {
	const tag = "tag:client"
	client := &tailcfg.Node{Tags: []string{"tag:other", tag}}
	ip := net.ParseIP("192.0.2.10")
	unsafe := []net.Addr{&net.IPNet{IP: net.IPv6loopback}, &net.IPNet{IP: net.IPv4(127, 0, 0, 1)}}
	all := append(unsafe, &net.IPNet{IP: ip})
	for _, peer := range []*tailcfg.Node{nil, {}, {Tags: []string{"tag:client-other"}}} {
		if destination(peer, tag, all) != nil {
			t.Fatal("admitted a peer without the required tag")
		}
	}
	if destination(client, tag, unsafe) != nil || destination(client, tag, nil) != nil {
		t.Fatal("accepted a missing or loopback destination")
	}
	if !destination(client, tag, all).Equal(ip) {
		t.Fatal("expected the local non-loopback IPv4 address")
	}
}
