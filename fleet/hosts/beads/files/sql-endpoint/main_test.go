package main

import (
	"net"
	"testing"

	"tailscale.com/tailcfg"
)

func TestInvalidClientTags(t *testing.T) {
	for _, value := range []string{"", " \n", "tag:", "tag:*", "tag:client\ninvalid", "tag:client\n\ntag:second", "tag:client,tag:second"} {
		if clientTags(value) != nil {
			t.Errorf("accepted invalid configuration %q", value)
		}
	}
}

func TestDestination(t *testing.T) {
	client := &tailcfg.Node{Tags: []string{"tag:other", "tag:client"}}
	second := &tailcfg.Node{Tags: []string{"tag:second"}}
	ip := net.ParseIP("192.0.2.10")
	unsafe := []net.Addr{&net.IPNet{IP: net.IPv6loopback}, &net.IPNet{IP: net.IPv4(127, 0, 0, 1)}}
	all := append(unsafe, &net.IPNet{IP: ip})
	single := clientTags("tag:client\n")
	if !destination(client, single, all).Equal(ip) || destination(second, single, all) != nil {
		t.Fatal("single-tag configuration must admit only the original client")
	}
	tags := clientTags("tag:client\ntag:second\n")
	for _, peer := range []*tailcfg.Node{nil, {}, {Tags: []string{"tag:other", "tag:client-other"}}} {
		if destination(peer, tags, all) != nil {
			t.Fatal("admitted a peer without the required tag")
		}
	}
	if destination(client, tags, unsafe) != nil || destination(client, tags, nil) != nil {
		t.Fatal("accepted a missing or loopback destination")
	}
	if !destination(client, tags, all).Equal(ip) || !destination(second, tags, all).Equal(ip) {
		t.Fatal("each configured tag must independently allow the local non-loopback IPv4 address")
	}
}
