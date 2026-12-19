## Is commercial usage allowed?

Yes.

## Can my app download areas for offline use?

Yes, as long as each download is at most 3,000 tiles and at most 50 MB, uses at most 4 parallel requests (or MapLibre Native's built-in offline download at its default settings), and sends a unique User-Agent identifying your app (web apps don't need to set one: browsers send a Referer automatically, which is enough). Larger areas or long routes can be saved as several separate downloads, each started by the user. For anything else, please [contact us](mailto:info@openfreemap.org). See the [Terms of Service](/tos/).

## Do you offer support and SLA guarantees?

The free public instance comes with no SLA guarantees or personalized support.

For businesses, there is OpenFreeMap Custom: your own subdomain, with SLA guarantees and personal support. It is currently available on request, please send an [email](mailto:info@openfreemap.org).

## What is the tech stack?

There is no tile server running; only nginx serving a Btrfs image with 300 million hard-linked files. This was my idea; I haven't read about anyone else doing this in production, but it works really well. (You can read more about it on [GitHub](https://github.com/hyperknot/openfreemap).)

There is no cloud, just dedicated servers.

Special thanks go to [Michael Barry](https://github.com/msbarry) for developing [Planetiler](https://github.com/onthegomap/planetiler). It made it possible to generate the tiles in 5 hours instead of 5 weeks.

The [styles](https://github.com/hyperknot/openfreemap-styles) are forked and heavily modified. The map schema is unmodified [OpenMapTiles](https://github.com/openmaptiles/openmaptiles).

## Attribution

Attribution is required. If you are using MapLibre, it is added automatically, you have nothing to do.

If you are using other clients, or if you are using this in printed media or video, please add the following attribution:

<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>

The OpenMapTiles and OpenStreetMap parts are required by their licenses. The OpenFreeMap part is optional, but it is nice if you do.

## License

The license of this project is [MIT](https://www.tldrlegal.com/license/mit-license). Map data is from [OpenStreetMap](https://www.openstreetmap.org/copyright). The licenses for included projects are listed in [LICENSE.md](https://github.com/hyperknot/openfreemap/blob/main/LICENSE.md).
