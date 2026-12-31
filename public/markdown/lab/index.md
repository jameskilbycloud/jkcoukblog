---
title: "Homelab – Hardware"
description: "Inside my homelab: a vSphere cluster on Nutanix NX nodes, 96 TB of storage, 25 GbE networking, and the design principles behind the hardware."
date: 2020-06-27T20:08:38+00:00
modified: 2026-12-31T00:52:30+00:00
author: James Kilby
url: https://jameskilby.co.uk/lab/
image: https://jameskilby.co.uk/wp-content/uploads/2024/07/IMG_6628-1-1024x372.jpeg
---

My homelab is a constantly evolving platform for learning, self-hosting, and running serious workloads — from VMware vSphere clusters and AI inference to network automation and cloud integration. It lives in a dedicated server room, built around a StarTech 25U open-frame rack, and extends into the cloud via Cloudflare.

[See also: Homelab Software →](https://jameskilby.co.uk/homelab-software/)

Live homelab power draw

—W

connecting…

What am I looking at?

That figure is what my homelab is drawing from the wall right now — a live reading, not a number I typed in once and forgot about.

Home Assistant asks each machine's management controller how much it is using: the Nutanix cluster reports its shared chassis power supplies over Redfish, and the Quanta storage server reports over IPMI. Those get added into a single whole-lab total.

Every 30 seconds Home Assistant pushes that total out to a Cloudflare Worker, which keeps the latest reading (and the last half hour of them, for the sparkline) at the edge. This page reads it straight back, so what you see is at most a minute or so behind reality. Nothing here talks to my house directly — the lab only ever pushes out.

Readings are taken at the power supplies, so the true draw at the socket is roughly 5–10% higher. If the dot turns grey, the lab has stopped reporting.

## Table of Contents

## At a Glance

Compute Nodes| Total RAM| Usable Storage| Network Uplinks  
---|---|---|---  
5 (3× NX-1365-G4 + HP Z840 + SYS-E200-8D)| 1,440 GB| 104.2 TiB| 25 GbE  
  
I would estimate the replacement value sits somewhere around £15–20k. This has been accumulated over the years through a mix of enterprise surplus finds and deliberate upgrades.

My hardware choices are driven by a consistent set of design principles — some are non-negotiable, others are strong preferences:

  * **vSphere compatibility** — HCL-listed hardware wherever possible, so certifications mean something
  * **IPMI / remote management** — everything must be operable headlessly
  * **Rack-mount form factor** — clean, manageable, and expandable
  * **Low-power 24/7 operation** — the lab runs continuously, so efficiency matters
  * **Noise** — not really a factor, as the lab lives in a dedicated server room
  * **Heat output** — not a major factor
  * **GPU** — essential in at least one node

## Physical Hardware

### Overview

![Homelab vSphere diagram: management cluster, vSAN ESA cluster and TrueNAS iSCSI storage](https://jameskilby.co.uk/wp-content/uploads/2024/12/vSphere-Overview-1024x530.png)

#### AI Cluster

This is a single HP Z840 running ESXi 8.0U3. It has been a key part of my lab since 2020, filling many different roles, and is now my AI workhorse.

Component | Description  
---|---  
Model | HP Z840  
CPU | 2x Intel Xeon E5-2673 v3 @ 2.40GHz (30MB cache, 105W)  
RAM | 256GB  
NIC 0 | Mellanox ConnectX-4 Lx (MT27710) 25GbE Dual Port  
Storage 0 | Intel Optane DC P4800X 750GB used for Local NVMe Datastore  
Storage 1 | Intel Optane DC P4800X 750GB used for Local NVMe Datastore  
Storage 2 | Intel 2TB NVMe used for Local NVMe Datastore  
GPU0 | NVIDIA GeForce GT 730 — display adapter only (the Z840 would not boot without a GPU installed; keeps the A10 free for compute)  
GPU1 | NVIDIA Ampere A10 (24 GB) — GPU compute: AI inference, LLM serving, and ML workloads  
Boot Volume | 2x1TB Raid 1  
  
### VCF Cluster

#### Nutanix NX – 3x NX-1365-G4

This is a significant resource that runs a lot of my workloads, but due to electricity costs it does not run all the time. It is made up of three nodes in a Supermicro BigTwin, each configured as below.

It runs VCF 9, with vSAN ESA providing the storage.

Component | Description  
---|---  
Model | NXS2U4NL12G400  
CPU | 2x Intel Xeon E5-2640 v3  
RAM | 256GB  
NIC | Intel Ethernet Controller XXV710 for 25GbE SFP28  
Boot Disk | 64 GB SATADOM  
SSD 1 | Samsung PM863 960GB  
SSD 2 | Samsung PM863 960GB  
SSD 3 | Samsung PM863 960GB  
  
### Low Power Cluster

#### Supermicro SYS-E200-8D

My low-power cluster is a single Supermicro SYS-E200-8D running vSphere 8. It is a compact Xeon D system with a 35W TDP, IPMI and onboard 10GbE, which fits the low-power 24/7 goal far better than the bigger hosts. It connects over 10GbE directly to the UniFi Dream Machine Beast.

Component | Description  
---|---  
Model | Supermicro SYS-E200-8D  
CPU | Intel Xeon D-1528 (6 cores / 12 threads, 1.9GHz, 35W)  
RAM | 128GB DDR4 ECC  
NIC | 2x 10GBase-T (Intel X552) + 6x 1GbE  
Management | Dedicated IPMI port  
Storage | 128GB NVMe (local)  
  
### Other Hardware

#### Apple Mac mini (M1)

An Apple Mac mini with the M1 chip and 8GB of unified memory. It is my dedicated Plex server, and I am migrating my low-power AI functions to it.

Component | Description  
---|---  
Model | Apple Mac mini (M1, 2020)  
CPU | Apple M1 (8-core CPU: 4 performance + 4 efficiency cores, 8-core GPU)  
RAM | 8GB unified memory  
  
## Storage

### Primary Storage

#### Quanta D51PH-1ULH (66.3 TiB usable)

Quanta server with 256GB of RAM running TrueNAS SCALE. This was originally configured with striped mirrors. I have changed this to a RAIDZ2 config, giving me a usable 66.3 TiB. This is presented as SMB/NFS and iSCSI to multiple environments. More details are [here](https://jameskilby.co.uk/2024/09/can-you-really-squeeze-96tb-in-1u/).

### Secondary Storage

#### QNAP TS-EC2480U-RP

This is my secondary storage, running TrueNAS SCALE with 32GB of RAM. It contains a mix of SATA hard drives and SATA SSDs and has a 10Gb connection to my network.

### Storage Summary

System | Drives | Protection | Raw (TiB) | Usable (TiB)  
---|---|---|---|---  
HP Z840 | 2x Intel Optane P4800X 750GB + 1x Intel 2TB NVMe | None (local datastores) | 3.18 | 3.18  
vSAN ESA (3x NX-1365-G4) | 9x Samsung PM863 960GB SATA SSD (3 per node) | RAID-5 (2+1) | 7.86 | 4.95  
Quanta D51PH-1ULH (primary TrueNAS) | 12x Seagate Exos 7E8 8TB SAS HDD (ST8000NM0075, 7200 rpm)  
Not counted: 2x Samsung SM863a 480GB SATA SSD (mirrored SLOG), 1x Samsung 850 EVO 2TB (boot) | RAIDZ2 | 87.31 | 66.30  
QNAP TS-EC2480U-RP (secondary TrueNAS) | 2x Intel D3-S4510 3.84TB SATA SSD | Mirror | 6.98 | 3.37  
| 3x Samsung 870 QVO 2TB + 1x Samsung 860 EVO 2TB SATA SSD | RAIDZ1 | 7.28 | 5.27  
| 4x Seagate IronWolf 8TB SATA HDD (ST8000VN004)  
Not counted: 2x SK hynix mSATA SSD (mirrored boot) | RAIDZ1 | 29.10 | 21.13  
**Total** |  |  | **141.71** | **104.20**  
  
Raw is the combined capacity of the data drives; usable is what is left after RAID or ZFS protection, as reported by TrueNAS and vSphere (the Intel SSD mirror is calculated the same way). Cache, log and boot devices are not counted. In total that is 141.7 TiB raw and 104.2 TiB usable.

## Network

### Physical Network

![Home network diagram: internet link, UDM Beast router, office and server room switches, vSAN cluster and storage](https://jameskilby.co.uk/wp-content/uploads/2026/08/NewHouseNet-4-1024x634.png) Model | Description  
---|---  
Ubiquiti Dream Machine Beast | Core Firewall  
MikroTik CRS504-4XQ-IN | Core Fibre Switch  
MikroTik CSS610-8P-2S+IN | PoE Switch  
MikroTik CRS305-1G-4S+ | Fibre to Ethernet Switch  
  
### Wireless Network

AP Model| Description  
---|---  
Ubiquiti UniFi AC-Pro| Access Point — Office  
Ubiquiti UniFi 6 Pro| Access Point — House  
Ubiquiti UniFi AC Lite| Access Point — House  
  
### WAN

WAN Provider | Description  
---|---  
Zen FTTP (via CityFibre) | 2300/2300 with a /29 IPv4