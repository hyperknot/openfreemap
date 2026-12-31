<a href="https://openfreemap.org/"><img src="https://openfreemap.org/logo.jpg" alt="logo" height="200" class="logo" /></a>

# OpenFreeMap

OpenFreeMap lets you display custom maps on your website and apps for free.

OpenFreeMap serves over 250 million unique visitors, 24 billion requests and 2 PB of data every month.

You can either [self-host](docs/self_hosting.md) or use our public instance. Everything is **open-source**, including the full production setup — there’s no 'open-core' model here. The map data comes from OpenStreetMap.

Using our **public instance** is completely free: there are no limits on the number of map views or requests. There’s no registration, no user database, no API keys, and no cookies. We aim to cover the running costs of our public instance through donations.

We also provide **weekly** full planet downloads in Btrfs, MBTiles and PMTiles formats.

#### Quick introduction and how to guide: [https://openfreemap.org/](https://openfreemap.org/)

## Goals of this project

The goal of this project is to provide free, production-quality vector-tile hosting using existing tools.

Currently these tools are: [OpenStreetMap](https://www.openstreetmap.org/copyright), [OpenMapTiles](https://github.com/openmaptiles/openmaptiles), [Planetiler](https://github.com/onthegomap/planetiler), [MapLibre](https://maplibre.org/), [Natural Earth](https://www.naturalearthdata.com/) and [Wikidata](https://www.wikidata.org/wiki/Wikidata:Main_Page).

Special thanks go to [Michael Barry](https://github.com/msbarry) for developing [Planetiler](https://github.com/onthegomap/planetiler). It made it possible to generate the tiles in 5 hours instead of 5 weeks.

The scope of this repo is limited (see below). Once we figure out the technical details, ideally, there should be few commits here, while everything continues to work: the map tiles are automatically generated, servers are automatically updated and load balancing takes care of any downtime.

The [styles repo](https://github.com/hyperknot/openfreemap-styles), on the other hand, is continuously being developed.

Contributions are more than welcome!

## Status of this project

- tilegen works
- linux_host works
- Weekly auto-updates work
- Servers in our public instance are currently:
  - 1 server running tilegen
  - 2 servers running linux_host
- The public instance is proxied through Cloudflare, with the linux_host servers as origins.
- The public instance has been the production basemap service of [MapHub](https://maphub.net/) since June 2024.

## Sponsoring

Please consider sponsoring our project on [GitHub Sponsors](https://github.com/sponsors/hyperknot).

Our bandwidth and planet downloads are generously sponsored by

<a href="https://www.cloudflare.com/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/cloudflare-white.svg"><img src="docs/assets/cloudflare.svg" alt="Cloudflare" height="36"></picture></a>

## Limitations of this project

The only way this project can possibly work is to be super focused about what it is and what it isn't. OpenFreeMap has the following limitations by design:

1. OpenFreeMap is not providing:
   - search or geocoding
   - route calculation, navigation or directions
   - static image generation
   - raster tile hosting
   - satellite image hosting
   - elevation lookup
   - custom tile or dataset hosting

2. OpenFreeMap is not something you can install locally. This repo is a deploy script specifically made to set up clean Ubuntu 24.04 servers or virtual machines. It uses [Fabric](https://www.fabfile.org/) and runs commands over SSH. With a single command it can set up a production-ready server, both the linux_host and tilegen components.

   This repo is Docker-free on purpose. For Docker-based versions made by the community, see [Community Docker images](#community-docker-images).

3. OpenFreeMap does not promise worry-free automatic updates for self-hosters. Only use the `auto_update` linux_host if you keep a close eye on this repo.

## Self hosting

See [self hosting docs](docs/self_hosting.md).

## What is the tech stack?

There is no tile server running; only Btrfs partition images with 300 million hard-linked files. This was my idea; I haven't read about anyone else doing this in production, but it works really well.

There is no cloud, just dedicated servers. The web server is nginx on Ubuntu 24.04.

## Btrfs images

Production-quality hosting of 300 million tiny files is hard. The average file size is just 450 byte. Dozens of tile servers have been written to tackle this problem, but they all have their limitations.

The original idea of this project is to avoid using tile servers altogether. Instead, the tiles are directly served from Btrfs partition images + hard links using an optimised nginx config. I wrote the [extract_mbtiles](tilegen/tilegen_lib/mbtiles.py) and [shrink_btrfs](tilegen/tilegen_lib/btrfs.py) helpers for this very purpose.

This replaces a running service with a pure, file-system-level implementation. Since the Linux kernel's file caching is among the highest-performing and most thoroughly tested codes ever written, it delivers serious performance.

I run some [benchmarks](docs/benchmark/README.md) on a Hetzner server, the aim was to saturate a gigabit connection. At the end, it was able to serve 30 Gbit on loopback interface, on cold nginx cache. The benchmark documents and tools remain available, but deployment does not expose benchmark or hard-coded debug operations.

## Code structure

The project has the following parts

#### deployment helpers - shared_lib/deploy_shared and shared_lib/ssh_lib

`linux_host/deploy_linux_host.py` and `tilegen/deploy_tilegen.py` set up clean Ubuntu 24.04 servers over SSH.

#### linux_host

Inside `linux_host`, the CLI entrypoint is `linux_host/scripts/linux_host.py`; reusable runtime code lives in `linux_host/linux_host_lib/`.

It does the following:

- Downloading btrfs images

- Downloading assets

- Mounting downloaded btrfs images

- Fetches version files

- Running the sync cron task (called every minute)

- Starting nginx once the images are mounted

You can run `./linux_host/scripts/linux_host.py --help` to see which options are available.

#### tilegen

_note: tilegen is 100% optional, as we are providing the processed full planet btrfs files for public download. You can download full planet images updated weekly, in Btrfs, MBTiles and PMTiles formats._

The `tilegen` script downloads a full planet OSM extract and runs it through Planetiler.

The created .mbtiles file is then extracted into a Btrfs partition image using the custom [extract_mbtiles](tilegen/tilegen_lib/mbtiles.py) helper. The partition is shrunk using the [shrink_btrfs](tilegen/tilegen_lib/btrfs.py) helper. The .mbtiles file is also converted to PMTiles.

Finally, all three files are uploaded to a public Cloudflare R2 bucket using rclone.

See [tilegen release cadence](docs/tilegen_release_cadence.md) for observed full-planet run timings and options for tightening the weekly release schedule.

#### styles - [styles repo](https://github.com/hyperknot/openfreemap-styles)

The default styles. I've already put countless hours into tweaking up some nice looking styles. Still, it'll take probably the most work in the long term future.

Of course, you are welcome to use custom styles.

## FAQ

### Tile versions

`https://tiles.openfreemap.org/planet/latest` always points to the latest deployed TileJSON. Tile URLs can use `/planet/latest/{z}/{x}/{y}.pbf`. Non-existing versions are automatically served as the latest version. TileJSON responses for `/planet/latest` and non-existing versions may be cached for up to 1 hour, and their tiles for up to 1 day; specific version URLs are cached long term.

### Inspecting tile data

If a feature or label seems wrong or missing, you can check the raw tile data. See [inspecting tiles](docs/inspecting_tiles.md).

### Full planet downloads

Full planet runs are uploaded weekly. You can download them in Btrfs, MBTiles and PMTiles formats. The files have the following URL patterns:

https://btrfs.openfreemap.com/areas/planet/{version}/tiles.btrfs (and .mbtiles, .pmtiles)

Use the [index file](https://btrfs.openfreemap.com/files.txt) to find out about versions. We keep the last 4 runs and the first run of each of the last 6 months; older runs are deleted.

_Note: MBTiles files are not required for this project. We provide them for your convenience, allowing you to use the processed planet tiles with any other tool of your choice._

### Public buckets

There are two public buckets:

- https://assets.openfreemap.com - contains fonts, sprites, styles, versions. index: [dirs](https://assets.openfreemap.com/dirs.txt), [files](https://assets.openfreemap.com/files.txt)
- https://btrfs.openfreemap.com - full planet runs. index: [dirs](https://btrfs.openfreemap.com/dirs.txt), [files](https://btrfs.openfreemap.com/files.txt)

### Domains

.org - the website and the public instance (tiles.openfreemap.org), proxied through Cloudflare \
.com - the public buckets on Cloudflare R2

### What about PMTiles and using the Cloud?

I would have loved to use PMTiles; they are a brilliant idea for serverless map hosting!

Unfortunately, on Cloudflare, range requests in 90 GB files have terrible latency, and on AWS, the data transfer costs can be prohibitive.

Of course, with normal usage, you might fall within cloud vendor's free tier, but the internet is full of stories about people receiving surprise bills from AWS, sometimes amounting to thousands of dollars. It only takes one bad crawling bot getting stuck in a loop on your website to trigger such a bill.

In short, using cloud vendors would make it impossible for me to offer this service for free — this project simply wouldn't exist.

## Community Docker images

These Docker-based versions are made by the community. They are unofficial and not maintained by OpenFreeMap; please report issues to their repos.

- [hbre/openfreemap](https://github.com/hbre/openfreemap) - linux_host as a Docker image for amd64 and arm64, kept in sync with this repo

If you make one, let me know and I'll add it here.

## Contributing

Contributors welcome!

Smaller tasks:

- Cloudflare worker for indexing the public buckets, instead of generating index files.
- [styles] Some of the POI icons are missing.

Bigger tasks:

- [styles] Split the styles to building blocks. For example, there should be a POI block, a label block, a road-style related block.

Future:

- Migrate to [Shortbread schema](https://shortbread-tiles.org/) and possibly [VersaTiles](https://versatiles.org/)

#### Dev setup

See [dev setup docs](docs/dev_setup.md).

## Changelog

##### v0.9

Updated Planetiler version to latest Updated OpenJDK to 24 via Temurin repo

##### v0.8

Lot of self-hosting related fixes.

Generating the domain inside the style TileJSON files dynamically (using nginx sub_filter).

Added SELF_SIGNED_CERTS variable for cases when the certificates are self-managed or self-signed is OK.

##### v0.7

MBTiles are now uploaded, next to the btrfs image files.

##### v0.6

Load-balancer implemented with new config format. Implemented relaxed mode for checking while deployments are happening.

##### v0.5

Using a "done" file in the R2 buckets to mark the upload as finished. All scripts are checking for this file now.

Monaco is generated daily, to avoid too frequent nginx reloads, which might be bad for the in-memory cache.

##### v0.4

Auto-update works!

Monaco is generated hourly. Set-latest runs every minute.

Planet is generated weekly, every Wednesday. Set-latest runs every Saturday.

##### v0.3

Lot of performance related problems with Cloudflare when using Round-Robin DNS. Works much better without any Cloudflare proxying, the browsers actually do a great job of client-side failover and selecting the best host.

Load-balancing script running in check mode again.

##### v0.2

Load-balancing script is running in write mode, updating records when needed.

##### v0.1

Everything works. 1 server for tilegen, 2 servers for linux_host. Load-balancing script is running in a read-only mode.

## Attribution

Attribution is required. If you are using MapLibre, it is added automatically, you have nothing to do.

If you are using other clients, or if you are using this in printed media or video, please add the following attribution:

<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>

The OpenMapTiles and OpenStreetMap parts are required by their licenses. The OpenFreeMap part is optional, but it is nice if you do.

## License

The license of this project is [MIT](https://www.tldrlegal.com/license/mit-license). Map data is from [OpenStreetMap](https://www.openstreetmap.org/copyright). The licenses for included projects are listed in [LICENSE.md](https://github.com/hyperknot/openfreemap/blob/main/LICENSE.md).
