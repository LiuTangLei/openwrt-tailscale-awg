# Template for release.py. The release contains both hashes and the shared rules.
{
    :local base "https://raw.githubusercontent.com/LiuTangLei/openwrt-tailscale-awg/refs/tags/mikrotik-v1.106.6-fix.1-files"
    :local owner "Tailscale AWG USB wizard v1"
    :local stage do={
# IPv4 only. Import once after checking the exit. This script does NOT enable clients.
# Preconditions: the isolated lab veth/firewall described in README and no FastTrack for these clients.
{
    :local lan "192.168.3.0/24"
    :local router "192.168.3.1"
    :local br "bridge"
    # The release wizard passes the detected LAN and bridge as arguments.
    :if ([:len [:tostr $1]]>0) do={:set lan $1; :set router $2; :set br $3}
    :local ve "tsawg-veth"
    :local inGuard [/ip/firewall/filter/find where comment="TSRAM inbound guard"]
    :local outGuard [/ip/firewall/filter/find where comment="TSRAM outbound guard"]
    :local before [:pick [/ip/firewall/mangle/find where dynamic=no and chain=prerouting] 0]
    :local natFirst [:pick [/ip/firewall/nat/find where dynamic=no] 0]
    :if ([:len $inGuard]!=1 || [:len $outGuard]!=1) do={:error "Missing or duplicate isolated container guards"}
    :if ([:len $natFirst]=0) do={:error "Expected existing WAN NAT"}
    :if ([:len [/interface/veth/find where name=$ve and running=yes]]!=1) do={:error "The container interface is not running"}
    :if ([:len [/ip/address/find where interface=$br and address=($router . "/24")]]!=1) do={:error "Check the LAN address"}
    :if ([:len [/routing/table/find where name="to-tsram"]]>0 || [:len [/ip/firewall/address-list/find where list~"^TSRAM-"]]>0) do={:error "Already configured or conflicting names"}
    :local anchor ([:len $before]=0)
    :if ($anchor) do={
        :set before [/ip/firewall/mangle/add chain=prerouting action=passthrough disabled=yes comment="TSRAM LAN anchor"]
    }
    /routing/table/add name=to-tsram fib
    /ip/route/add routing-table=to-tsram dst-address=0.0.0.0/0 gateway=172.18.24.2@main distance=1 comment="TSRAM LAN exit"
    /ip/route/add routing-table=to-tsram dst-address=0.0.0.0/0 blackhole distance=254 comment="TSRAM LAN guard"
    :foreach p in={"0.0.0.0/8";"10.0.0.0/8";"100.64.0.0/10";"127.0.0.0/8";"169.254.0.0/16";"172.16.0.0/12";"192.168.0.0/16";"224.0.0.0/4";"240.0.0.0/4"} do={
        /ip/firewall/address-list/add list=TSRAM-local address=$p comment="TSRAM LAN local"
    }
    /ip/firewall/filter/add chain=forward action=accept in-interface=$ve out-interface=$br connection-state=established,related dst-address-list=TSRAM-live comment="TSRAM LAN responses" place-before=$inGuard
    /ip/firewall/filter/add chain=forward action=accept in-interface=$br out-interface=$ve src-address=$lan src-address-list=TSRAM-live dst-address-list=!TSRAM-local connection-state=new,established,related comment="TSRAM LAN requests" place-before=$outGuard
    /ip/firewall/mangle/add chain=forward out-interface=$ve protocol=tcp tcp-flags=syn tcp-mss=1241-65535 src-address-list=TSRAM-live action=change-mss new-mss=1240 passthrough=yes comment="TSRAM LAN MSS out" place-before=$before
    /ip/firewall/mangle/add chain=forward in-interface=$ve protocol=tcp tcp-flags=syn tcp-mss=1241-65535 dst-address-list=TSRAM-live action=change-mss new-mss=1240 passthrough=yes comment="TSRAM LAN MSS in" place-before=$before
    :foreach proto in={"udp";"tcp"} do={
        /ip/firewall/mangle/add chain=prerouting in-interface=$br src-address=$lan src-address-list=TSRAM-live dst-address=$router protocol=$proto dst-port=53 action=mark-routing new-routing-mark=to-tsram passthrough=no comment=("TSRAM LAN DNS " . $proto) place-before=$before
        /ip/firewall/nat/add chain=dstnat in-interface=$br src-address=$lan src-address-list=TSRAM-live dst-address=$router protocol=$proto dst-port=53 action=dst-nat to-addresses=1.1.1.1 comment=("TSRAM LAN DNS " . $proto) place-before=$natFirst
    }
    /ip/firewall/mangle/add chain=prerouting in-interface=$br src-address=$lan src-address-list=TSRAM-live dst-address-type=!local dst-address-list=!TSRAM-local action=mark-routing new-routing-mark=to-tsram passthrough=no comment="TSRAM LAN internet" place-before=$before
    :if ($anchor) do={/ip/firewall/mangle/remove $before}
    :put "LAN rules staged."
}

    }
    :local undo do={
# Revert the dedicated LAN policy. Keep the container and subnet advertisement.
{
    /system/scheduler/remove [find where name="tsusb-watch" and comment="Tailscale USB routing"]
    /system/script/remove [find where name="tsusb-watch" and comment="Tailscale USB routing"]
    /ip/firewall/address-list/remove [find where list="TSRAM-live" and comment="TSUSB LAN enabled"]
    /ip/firewall/address-list/remove [find where list="TSRAM-live" and comment="TSRAM LAN enabled"]
    /ip/firewall/mangle/remove [find where comment~"^TSRAM LAN "]
    /ip/firewall/nat/remove [find where comment~"^TSRAM LAN "]
    /ip/firewall/filter/remove [find where comment~"^TSRAM LAN "]
    /ip/route/remove [find where routing-table="to-tsram" and comment~"^TSRAM LAN "]
    /ip/firewall/address-list/remove [find where list="TSRAM-local" and comment="TSRAM LAN local"]
    /routing/table/remove [find where name="to-tsram"]
}

    }
    :local persist do={
# Import once after the existing LAN trial and the USB client have been verified.
# Match these names and addresses to the real router. A missing disk allows WAN.
{
    :local drive "usb2-part1"
    :local subnet "192.168.3.0/24"
    :if ([:len [:tostr $1]]>0) do={:set drive $1; :set subnet $2}
    :local diskOk ([:len [/disk/find where slot=$drive and mounted=yes and fs="ext4"]]=1)
    :local node [/container/find where name="tsawg-usb" and running=yes and start-on-boot=yes]
    :local temp [/ip/firewall/address-list/find where list="TSRAM-live" and comment="TSRAM LAN enabled" and dynamic=yes]
    :if (!$diskOk || [:len $node]!=1 || [:len $temp]!=1) do={:error "Check the mounted disk, running client and RAM trial"}
    :if ([:tostr [/container/get $node root-dir]]!=("/" . $drive . "/tsawg/root") || [:tostr [/ip/firewall/address-list/get $temp address]]!=$subnet) do={:error "Unexpected USB root or LAN"}
    :if ([:len [/system/scheduler/find where name="tsusb-watch"]]>0 || [:len [/system/script/find where name="tsusb-watch"]]>0 || [:len [/ip/firewall/address-list/find where list="TSRAM-live"]]!=1) do={:error "Conflicting USB policy"}
    :local cut [:find $subnet ".0/24"]
    :if ([:typeof $cut]!="num") do={:error "Expected a /24 LAN"}
    :local prefix [:pick $subnet 0 $cut]
    /ip/firewall/address-list/add list=TSRAM-live address=($prefix . ".1-" . $prefix . ".254") comment="TSUSB LAN enabled"
    /system/script/add name=tsusb-watch comment="Tailscale USB routing" policy=read,write,test source={
        :local rule [/ip/firewall/address-list/find where list="TSRAM-live" and comment="TSUSB LAN enabled"]
        :if ([:len $rule]!=1) do={:error "Check TSUSB LAN entry"}
        :local off [/ip/firewall/address-list/get $rule disabled]
        :local age [/system/resource/get uptime]
        :local rootPath [:tostr [/container/get [find where name="tsawg-usb"] root-dir]]
        :local usb [:pick $rootPath 1 [:find $rootPath "/" 1]]
        :local diskOk ([:len [/disk/find where slot=$usb and mounted=yes and fs="ext4"]]=1)
        :if (!$diskOk) do={
            :if (!$off && $age>30s) do={
                /ip/firewall/address-list/disable $rule
                :log warning "TSUSB: drive absent, LAN and DNS use WAN"
            }
            :return 0
        }
        :if ($off) do={
            /ip/firewall/address-list/enable $rule
            :log info "TSUSB: LAN and DNS via Tailscale"
        }
        :if ($off || ($age>25s && $age<2m)) do={
            :local node [/container/find where name="tsawg-usb" and stopped=yes and start-on-boot=yes]
            :if ([:len $node]=1 && [/file/get ($usb . "/tsawg/state/tailscaled.state") size]>500 && [/file/get ($usb . "/tsawg/bin/tailscaled") size]>1000000) do={/container/start $node}
        }
    }
    /system/script/run tsusb-watch
    /system/scheduler/add name=tsusb-watch start-time=startup interval=10s on-event=tsusb-watch policy=read,write,test comment="Tailscale USB routing"
    /ip/firewall/address-list/remove $temp
}

    }
    :local web do={
# Optional. Configure TS_WEBFIG_NODE and TS_WEBFIG_ADMINS in tsram-env first.
# The only reachable management service here is the RouterOS HTTP listener.
{
    :local guard [/ip/firewall/filter/find where comment="TSRAM no router access" and chain=input and action=drop and !disabled]
    :local n [/container/envs/find where list="tsram-env" and key="TS_WEBFIG_NODE"]
    :local a [/container/envs/find where list="tsram-env" and key="TS_WEBFIG_ADMINS"]
    :if ([:len $guard]!=1 || [:len $n]!=1 || [:len $a]!=1) do={:error "Check container settings and input guard"}
    :if ([:tostr [/ip/firewall/filter/get $guard in-interface]]!="tsawg-veth") do={:error "Wrong input guard interface"}
    :if ([:len [/ip/service/find where name="www" and port=80 and disabled=no and dynamic=no]]!=1) do={:error "Expected an existing WWW service on port 80"}
    :if ([:len [/ip/address/find where interface="tsawg-veth" and address="172.18.24.1/30"]]!=1) do={:error "Unexpected veth address"}
    :if ([:len [/ip/firewall/filter/find where comment="TSRAM WebFig"]]>0 || [:len [/ip/route/find where comment="TSRAM WebFig"]]>0) do={:error "Review existing WebFig rules before installing"}
    :local node [:toip [/container/envs/get $n value]]
    :local admins [:toarray [/container/envs/get $a value]]
    :if ([:typeof $node]!="ip" || [:len $admins]=0) do={:error "Missing Tailscale addresses"}
    :if (!($node in 100.64.0.0/10)) do={:error "Expected a Tailscale node IPv4"}
    :local seen ","
    :foreach entry in=$admins do={
        :local peer [:toip $entry]
        :if ([:typeof $peer]!="ip" || [:tostr $peer]!=[:tostr $entry]) do={:error "Expected single IPv4 addresses"}
        :if (!($peer in 100.64.0.0/10) || $peer=$node) do={:error "Expected distinct Tailscale client IPv4 addresses"}
        :if ([:typeof [:find $seen ("," . $peer . ",")]]="num") do={:error "Duplicate client"}
        :set seen ($seen . $peer . ",")
        :if ([:len [/ip/route/find where dst-address=($peer . "/32") and routing-table=main]]>0) do={:error "Client route already exists"}
    }
    :foreach entry in=$admins do={
        :local peer [:toip $entry]
        /ip/route/add dst-address=($peer . "/32") gateway=172.18.24.2 routing-table=main comment="TSRAM WebFig"
        /ip/firewall/filter/add chain=input action=accept in-interface=tsawg-veth src-address=$peer dst-address=172.18.24.1 protocol=tcp dst-port=80 connection-state=new,established place-before=$guard comment="TSRAM WebFig"
    }
}

    }
    :local fetchFile do={
        :local urlPath $1
        :local f $2
        :local sizeBytes $3
        :local expected $4
        :if ([:len [/file/find where name=$f]]>0) do={:error ("File exists: " . $f)}
        /tool/fetch url=$urlPath dst-path=$f check-certificate=yes duration=8m as-value
        :if ([/file/get $f size]!=$sizeBytes) do={:error ("Incomplete download: " . $f)}
        :local hashes ""
        :for offsetBytes from=0 to=($sizeBytes - 1) step=32768 do={
            :local block ([/file/read file=$f offset=$offsetBytes chunk-size=32768 as-value]->"data")
            :set hashes ($hashes . [:convert $block transform=sha512 to=raw])
        }
        :if ([:convert $hashes transform=sha512 to=hex]!=$expected) do={:error ("Checksum mismatch: " . $f)}
        :put ("Verified " . $f)
    }
    :local waitStop do={
        :for i from=1 to=120 do={
            :if ([/container/get $1 stopped]) do={:return true}
            :delay 1s
        }
        :error "Container did not reach stopped state. Inspect /container/print."
    }
    :local waitRun do={
        :for i from=1 to=45 do={
            :if ([/container/get $1 running]) do={:return true}
            :delay 1s
        }
        :error "Container not running. Check USB, package, RAM and device mode."
    }
    :local readFile do={
        :local id [/file/find where name=$1]
        :if ([:len $id]=0) do={:return ""}
        :return [:tostr [/file/get $id contents]]
    }
    # Remove only optional rules created by this wizard attempt. The USB
    # container, its identity and the ordinary WAN fallback are untouched.
    :local cleanup do={
        /ip/firewall/filter/remove [find where comment="TSRAM subnet" and chain=forward and in-interface=tsawg-veth]
        /ip/firewall/filter/remove [find where comment="TSRAM WebFig" and chain=input and in-interface=tsawg-veth]
        /ip/route/remove [find where comment="TSRAM WebFig" and gateway=172.18.24.2]
        /container/envs/remove [find where list="tsram-env" and key~"^TS_WEBFIG_"]
    }
    :local tailIP do={
        :local addr [:toip $1]
        :if ([:typeof $addr]!="ip" || [:tostr $addr]!=$1) do={:error "Use a single Tailscale IPv4 address"}
        :if (!($addr in 100.64.0.0/10)) do={:error "Expected an address in 100.64.0.0/10"}
    }
    :put "Tailscale AWG for RouterOS ARMv7 - USB setup"
    :if ([:pick $base 0 8]!="https://") do={:error "Use the generated release wizard"}
    :if ([/system/resource/get architecture-name]!="arm") do={:error "This build requires 32-bit ARMv7"}
    :if (![/system/device-mode/get container]) do={:error "Enable containers with /system/device-mode/update container=yes and confirm physically, then retry"}
    :local existing [/container/find where name="tsawg-usb"]
    :if ([:len $existing]>0) do={
        :if ([/container/get $existing comment]!=$owner) do={:error "An existing USB installation was left untouched"}
    }
    :local disks [/disk/find where mounted=yes and fs="ext4" and slot~"^usb" and mount-read-only=no]
    :if ([:len $disks]=0) do={:error "Mount a writable USB ext4 disk first. Setup never formats disks."}
    :local drive [:tostr [/disk/get [:pick $disks 0] slot]]
    :if ([:len $disks]>1) do={
        :foreach d in=$disks do={:put [:tostr [/disk/get $d slot]]}
        :set drive [/terminal/ask prompt="USB slot: "]
    }
    :local diskId [/disk/find where slot=$drive and mounted=yes and fs="ext4" and mount-read-only=no]
    :if ([:len $diskId]!=1 || !($drive~"^usb[0-9]+(-part[0-9]+)?\$") || [:tostr [/disk/get $diskId mount-point]]!=$drive) do={:error "Check USB slot and mount point"}
    :local path ($drive . "/tsawg")
    :local stateDir ($path . "/state/")
    :local finalizing ($stateDir . "finalizing")
    # A completed install has both markers cleared. Any marker means this
    # wizard must finish or resume the attempt instead of reporting success.
    :if ([:len $existing]>0) do={
        :if ([:tostr [/container/get $existing root-dir]]!=("/" . $path . "/root")) do={:error "Check the original USB disk slot"}
        :if ([/container/get $existing start-on-boot] && [:len [/file/find where name=$finalizing]]=0 && [:len [/file/find where name=($stateDir . "enroll")]]=0) do={
            :put "Already installed. No changes made."
            /container/print without-paging proplist=name,interface,memory-current where name="tsawg-usb"
            /ip/firewall/filter/print stats without-paging where comment~"^TSRAM LAN "
            :return 0
        }
    }
    :local br "bridge"
    :if ([:len [/interface/bridge/find where name=$br and disabled=no]]!=1) do={
        :set br [/terminal/ask prompt="LAN bridge name: "]
    }
    :local lanId [/ip/address/find where interface=$br and disabled=no and dynamic=no]
    :if ([:len [/interface/bridge/find where name=$br and disabled=no]]!=1 || [:len $lanId]!=1) do={:error "Expected one IPv4 address on the LAN bridge"}
    :local addrText [:tostr [/ip/address/get $lanId address]]
    :local lanIP [:toip [:pick $addrText 0 [:find $addrText "/"]]]
    :local net ([:tostr [/ip/address/get $lanId network]] . "/24")
    :if (!($addrText~"/24\$") || !(($lanIP in 192.168.0.0/16) || ($lanIP in 10.0.0.0/8) || ($lanIP in 172.16.0.0/12)) || ($lanIP in 172.18.24.0/24)) do={:error "Expected a private /24 LAN separate from 172.18.24.0/30"}
    :if ([:len [/interface/list/member/find where list="WAN" and disabled=no]]=0 || [:len [/interface/list/member/find where list="WAN" and interface=$br]]>0) do={:error "Check the WAN interface list"}
    :if ([:len [/ip/firewall/nat/find where chain=srcnat and action=masquerade and out-interface-list="WAN" and !disabled]]=0) do={:error "Expected working WAN list masquerade"}
    :local first [:pick [/ip/firewall/filter/find where dynamic=no] 0]
    :if ([:len $first]=0) do={:error "Set up the router firewall first"}
    :local exitIP ""
    :local advertise "no"
    :local admins ""
    :local doRoute "no"
    :local nodeId $existing
    :if ([:len $existing]=0) do={
        :if ([/disk/get $diskId free]<67108864 || [/system/resource/get free-memory]<39845888) do={:error "Need 64 MiB free on USB and 38 MiB free RAM"}
        :if ([:len [/file/find where name=$path]]>0 || [:len [/interface/find where name="tsawg-veth"]]>0 || [:len [/container/mounts/find where list="tsusb-mount"]]>0 || [:len [/container/envs/find where list="tsram-env"]]>0) do={:error "Existing files, veth or settings. Review the manual guide before proceeding."}
        :foreach a in=[/ip/route/find where connect] do={
            :local prefix [/ip/route/get $a dst-address]
            :if ((172.18.24.1 in $prefix) || (172.18.24.2 in $prefix)) do={:error "Veth subnet already in use"}
        }
        :if ([:len [/ip/firewall/filter/find where comment~"^TSRAM "]]>0 || [:len [/ip/route/find where comment~"^TSRAM "]]>0) do={:error "Existing TSRAM rules"}
        :put ("USB " . $drive . ", LAN " . $net . " on " . $br . ". Check all WAN members, including any backup modem.")
        /interface/list/member/print without-paging where list="WAN"
        :set exitIP [/terminal/ask prompt="AWG exit node Tailscale IPv4: "]
        $tailIP $exitIP
        :if ([/terminal/ask prompt="Send public LAN IPv4 and router-bound client DNS via the exit? [y/N] "]="y") do={:set doRoute "yes"}
        :if ([/terminal/ask prompt="Advertise this LAN to your tailnet? Requires approval and ACLs. [y/N] "]="y") do={:set advertise "yes"}
        :set admins [/terminal/ask prompt="WebFig admin Tailscale IPv4s, comma-separated (Enter disables): "]
        :if ([:len $admins]>0) do={
            :local seen ","
            :foreach peer in=[:toarray $admins] do={
                $tailIP [:tostr $peer]
                :if ([:typeof [:find $seen ("," . $peer . ",")]]="num") do={:error "Duplicate admin"}
                :set seen ($seen . $peer . ",")
            }
            :if ($seen!=("," . $admins . ",")) do={:error "Invalid client list"}
            :if ([:len [/ip/service/find where name="www" and port=80 and disabled=no and dynamic=no]]!=1) do={:error "WebFig needs the existing HTTP service on port 80"}
            :put ("WebFig/HTTP over Tailscale on TCP 8080 for " . $admins)
        }
        :put ("Exit " . $exitIP . ", route LAN " . $doRoute . ", advertise " . $advertise . ". Keys stay on the USB drive.")
        :if ($doRoute="yes") do={:put "Tunnel failure blocks public IPv4. An absent drive allows direct WAN and DNS."}
        :if ([/terminal/ask prompt="Type INSTALL to continue: "]!="INSTALL") do={:put "Cancelled. No changes."; :return 0}
    } else={
        :local envGet do={:return [:tostr [/container/envs/get [find where list="tsram-env" and key=$1] value]]}
        :if ([$envGet "TS_LAN"]!=$net || [$envGet "TS_BRIDGE"]!=$br) do={:error "LAN changed. Review the existing setup."}
        :set doRoute [$envGet "TS_ROUTE"]
        :set advertise [$envGet "TS_ADVERTISE"]
        :set exitIP [$envGet "TS_EXIT"]
        :set admins [$envGet "TS_ADMINS"]
        :put ("Pending or interrupted installation on " . $drive . " for exit " . $exitIP . ", route LAN " . $doRoute . ", advertise " . $advertise . ", admins " . $admins)
        :if ([/terminal/ask prompt="Type RESUME to retry sign-in and verification: "]!="RESUME") do={:return 0}
        # Re-arm the readiness marker first, then remove only this wizard's
        # optional rules so finalization can be repeated without duplicates.
        :if ([:len [/file/find where name=($stateDir . "enroll")]]=0) do={
            /file/add name=($stateDir . "enroll") type=file contents="pending"
        }
        /container/set $nodeId start-on-boot=no
        :if ([:len [/file/find where name=$finalizing]]>0) do={
            :if ($doRoute="yes") do={$undo}
            $cleanup
        }
    }
    :if ($doRoute="yes") do={
        :if (![/system/device-mode/get scheduler] || [:len [/routing/table/find where name="to-tsram"]]>0 || [:len [/ip/firewall/address-list/find where list~"^TSRAM-"]]>0 || [:len [/system/scheduler/find where name="tsusb-watch"]]>0 || [:len [/system/script/find where name="tsusb-watch"]]>0) do={:error "Check scheduler and existing LAN policy"}
        :if ([:len [/ip/firewall/mangle/find where comment~"^TSRAM LAN "]]>0 || [:len [/ip/firewall/nat/find where comment~"^TSRAM LAN "]]>0) do={:error "Existing LAN rules"}
    }
    :if ([:len $existing]=0) do={
        :put "Fetching the ARMv7 build to USB"
        :local archive ($drive . "/tsawg-boot.part")
        :local client ($drive . "/tsawg-client.part")
        :if ([:len [/file/find where name=$archive]]>0 || [:len [/file/find where name=$client]]>0) do={:error "Review existing tsawg-*.part files on USB"}
        :onerror problem in={
            $fetchFile ($base . "/boot.tar") $archive 2141184 "174a05e7c42f3a239c9366b336af4d748de3218931947023f658a2ebad7a7ea0365dcebb26d8fbfabf55f38a6f02de584d1010eb2a99f5034bb0e8b70950d4a5"
            $fetchFile ($base . "/tailscaled") $client 21168252 "7c947cf3a3088bcc0788cf9b5b8eb83905aa09f5fadb901eef3d9826be6c0a4a68da1e78621269fb674583a5d9efa637bab85b59b86efb6c9df654e3a86955e7"
        } do={
            /file/remove [find where name=$archive]
            /file/remove [find where name=$client]
            :error ("Download failed. Check time, DNS, HTTPS and free USB space, then retry. " . $problem)
        }
        :if ([:len [/disk/find where slot=$drive and mounted=yes and fs="ext4"]]!=1) do={:error "USB drive was disconnected"}
        /file/add name=$path type=directory
        /file/add name=($path . "/bin") type=directory
        /file/add name=($path . "/state") type=directory
        /file/set [find where name=$archive] name=($path . "/boot.tar")
        /file/set [find where name=$client] name=($path . "/bin/tailscaled")
        /file/add name=($stateDir . "enroll") type=file contents="pending"
        /interface/veth/add name=tsawg-veth address=172.18.24.2/30 gateway=172.18.24.1 comment="TSRAM veth"
        /ip/address/add interface=tsawg-veth address=172.18.24.1/30 comment="TSRAM gateway"
        /ip/firewall/filter/add chain=input in-interface=tsawg-veth action=drop comment="TSRAM no router access" place-before=$first
        /ip/firewall/filter/add chain=forward in-interface=tsawg-veth out-interface-list=WAN src-address=172.18.24.2 action=accept comment="TSRAM uplink" place-before=$first
        /ip/firewall/filter/add chain=forward out-interface=tsawg-veth dst-address=172.18.24.2 connection-state=established,related action=accept comment="TSRAM replies" place-before=$first
        /ip/firewall/filter/add chain=forward in-interface=tsawg-veth action=drop comment="TSRAM inbound guard" place-before=$first
        /ip/firewall/filter/add chain=forward out-interface=tsawg-veth action=drop comment="TSRAM outbound guard" place-before=$first
        /container/mounts/add list=tsusb-mount src=("/" . $path . "/bin") dst="/opt/ts"
        /container/mounts/add list=tsusb-mount src=("/" . $path . "/state") dst="/var/lib/tailscale"
        /container/envs/add list=tsram-env key=TS_EXIT value=$exitIP
        /container/envs/add list=tsram-env key=TS_LAN value=$net
        /container/envs/add list=tsram-env key=TS_BRIDGE value=$br
        /container/envs/add list=tsram-env key=TS_ROUTE value=$doRoute
        /container/envs/add list=tsram-env key=TS_ADVERTISE value=$advertise
        /container/envs/add list=tsram-env key=TS_ADMINS value=$admins
        /container/envs/add list=tsram-env key=TS_REQUIRE_STATE value="1"
        /container/add name=tsawg-usb file=($path . "/boot.tar") interface=tsawg-veth root-dir=($path . "/root") layer-dir=($path . "/layers") mountlists=tsusb-mount envlists=tsram-env dns=1.1.1.1,9.9.9.9 memory-max=33554432 start-on-boot=no logging=no comment=$owner
        :delay 2s
        :set nodeId [/container/find where name="tsawg-usb" and comment=$owner]
    } else={
        :if ([/container/get $nodeId running]) do={/container/stop $nodeId}
    }
    $waitStop $nodeId
    :foreach f in={"progress";"login.url";"node.ip"} do={
        /file/remove [find where name=($stateDir . $f)]
    }
    /container/start $nodeId
    $waitRun $nodeId
    :local prev ""
    :local link ""
    :local nodeIP ""
    :local ready false
    :local tries 0
    :while (!$ready && $tries<480) do={
        :delay 2s
        :set tries ($tries + 1)
        :local msg [$readFile ($stateDir . "progress")]
        :if ([:pick $msg 0 6]="error ") do={:error ($msg . " Fix the cause and rerun the command.")}
        :if ($msg!=$prev && [:len $msg]>0) do={:put $msg; :set prev $msg}
        :local urlNow [$readFile ($stateDir . "login.url")]
        :if ($urlNow!=$link && [:pick $urlNow 0 30]="https://login.tailscale.com/a/") do={
            :set link $urlNow
            :put ("Open privately to sign in: " . $link)
        }
        :if ([:len $nodeIP]=0) do={
            :set nodeIP [$readFile ($stateDir . "node.ip")]
            :if ([:len $nodeIP]>0) do={$tailIP $nodeIP; :put ("Node " . $nodeIP . ". Check any exit allowlist now.")}
        }
        :if ($msg="ready" && [:len $nodeIP]>0) do={:set ready true}
        :if (![/container/get $nodeId running]) do={:error "Setup stopped. Check the USB and memory, then rerun."}
    }
    :if (!$ready) do={:error "Setup timeout. LAN unchanged. Rerun to resume."}
    # Persist the finalizing marker before the first irreversible step. A hard
    # interruption from here on is distinguishable from a completed install.
    # It is cleared only after every optional policy step has finished.
    :if ([:len [/file/find where name=$finalizing]]=0) do={
        /file/add name=$finalizing type=file contents="finalizing"
    }
    :onerror setupError in={
        :if ([:len $admins]>0) do={
            /container/envs/add list=tsram-env key=TS_WEBFIG_NODE value=$nodeIP
            /container/envs/add list=tsram-env key=TS_WEBFIG_ADMINS value=$admins
            $web
        }
        /container/stop $nodeId
        $waitStop $nodeId
        :if ([/file/get ($stateDir . "tailscaled.state") size]<500) do={:error "Check the saved Tailscale identity"}
        /file/remove [find where name=($stateDir . "enroll")]
        :delay 2s
        :if ([/container/get $nodeId stopped]) do={/container/start $nodeId}
        $waitRun $nodeId
        :delay 5s
        :if (![/container/get $nodeId running]) do={:error "Startup failed. LAN unchanged."}
        :if ($advertise="yes") do={
            /ip/firewall/filter/add chain=forward action=accept in-interface=tsawg-veth out-interface=$br src-address=172.18.24.2 dst-address=$net connection-state=new,established,related comment="TSRAM subnet" place-before=[find where comment="TSRAM inbound guard"]
            :put ("Approve " . $net . " in Tailscale Machines and review ACLs.")
        }
        :if ($doRoute="yes") do={
            $stage $net [:tostr $lanIP] $br
            :delay 1s
            :if ([:len [/ip/route/find where comment="TSRAM LAN exit" and active=yes]]!=1) do={:error "Inactive exit route"}
            /ip/firewall/address-list/add list=TSRAM-live address=$net dynamic=yes comment="TSRAM LAN enabled"
            # usb-watch requires start-on-boot, but finalizing remains until it succeeds.
            /container/set $nodeId start-on-boot=yes
            $persist $drive $net
            :put "LAN policy enabled. Check a new client connection on the exit node."
        } else={
            /container/set $nodeId start-on-boot=yes
        }
    } do={
        /container/set $nodeId start-on-boot=no
        :if ($doRoute="yes") do={$undo}
        :if ([/container/get $nodeId running]) do={/container/stop $nodeId}
        $waitStop $nodeId
        $cleanup
        :if ([:len [/file/find where name=($stateDir . "enroll")]]=0) do={
            /file/add name=($stateDir . "enroll") type=file contents="pending"
        }
        :error ("Setup incomplete. Optional rules rolled back; node state kept. Rerun and choose RESUME. " . $setupError)
    }
    /file/remove [find where name=$finalizing]
    :if ([:len $admins]>0) do={:put ("WebFig for selected admins: http://" . $nodeIP . ":8080/")}
    :put ("Tailscale AWG installed on " . $drive . ". Run /ctl check in the container shell for diagnostics.")
}
