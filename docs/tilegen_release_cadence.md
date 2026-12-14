# tilegen release cadence

This document describes how full-planet tile releases are generated and deployed.

## Schedule

The tilegen cron file is `tilegen/cron.d/ofm_tilegen`.

Planet release jobs run in UTC:

| Time                                   | Job                             |
| -------------------------------------- | ------------------------------- |
| Sunday 08:00                           | Build and upload planet tiles   |
| Tuesday 02:00 to 23:50, every 10 min   | Set the deployed planet version |
| Wednesday 08:30                        | Purge old runs (all areas)      |

Monaco is built daily at 03:30 and its deployed version is set every 10 minutes from 01:00 to 02:50, so a Monaco build is deployed the next morning.

The planet switch starts at 02:00, the lowest traffic hour, because every switch makes clients fetch new tile URLs and the CDN cache refills from the tile servers.

Once the latest version is deployed, later `set-version` runs in the window do nothing. It uses rclone with credentials, so every error sends a Telegram alert and the next run retries. Telegram is only used for failures.

A job that never starts can't send an alert, e.g. when cron (as `ofm`) can't append to a root-owned log file. So every cron job that succeeds also sends a heartbeat to `<heartbeat_url>/tilegen-<command>[-<area>]` (`heartbeat_url` in the tilegen config), e.g. `tilegen-make-tiles-planet`. The monitoring service sends an alert when the heartbeats stop. Runs without `OFM_CRON=1` send no heartbeat. Deploy also fixes ownership of the log files.

### Rolling back

During a set-version window, the next cron run overwrites a manual rollback. First comment out the set-version line in `/etc/cron.d/ofm_tilegen`, then run `set-version {area} --version OLD`. Only retained runs (see below) can be rolled back to.

Cron runs all jobs as the `ofm` runtime user. The equivalent manual build command is:

```bash
cd /data/ofm/src && sudo -u ofm env PYTHONUNBUFFERED=1 ./tilegen/scripts/tilegen.py make-tiles planet --upload
```

The equivalent manual deploy command is:

```bash
cd /data/ofm/src && sudo -u ofm env PYTHONUNBUFFERED=1 ./tilegen/scripts/tilegen.py set-version planet
```

## Upstream OSM planet timing

OpenStreetMap snapshots the full planet database on Monday. The snapshot date is encoded in the filename, for example `planet-260518.osm.pbf` is the `2026-05-18` snapshot.

The PBF files are published later at <https://planet.openstreetmap.org/pbf/>. The `.md5` checksum appears after the PBF file and marks the release as complete.

The Sunday 08:00 UTC build time is chosen to give the OSM planet release enough time to finish before Planetiler downloads the latest planet.

## Build pipeline

`make-tiles planet --upload` creates one versioned run directory under:

```text
/data/ofm/tilegen/runs/planet/{version}_pt
```

The run version is based on the run start timestamp, for example:

```text
20260526_232801_pt
```

The pipeline is:

1. Run Planetiler and create `tiles.mbtiles`.
2. Update MBTiles metadata.
3. Write SHA256 checksum for `tiles.mbtiles`.
4. Upload `tiles.mbtiles` to the Btrfs bucket.
5. Extract MBTiles into a Btrfs image.
6. Shrink the Btrfs image.
7. Write SHA256 checksum for `tiles.btrfs`.
8. Upload `tiles.btrfs`.
9. Delete the local Btrfs image to save disk space.
10. Convert `tiles.mbtiles` to `tiles.pmtiles`.
11. Verify `tiles.pmtiles`.
12. Write SHA256 checksum for `tiles.pmtiles`.
13. Upload `tiles.pmtiles`.
14. Move Btrfs logs and stats into the run `logs/` directory, which is not uploaded.
15. Upload remaining small files (including the Planetiler logs) and `SHA256SUMS`.
16. Create the remote `done` marker.
17. Rebuild the `ofm-btrfs` bucket indexes.

The remote run is uploaded under:

```text
remote:ofm-btrfs/areas/planet/{version}_pt
```

The `done` file marks a run as complete. Version discovery only considers runs that have this marker.

## Deploy pipeline

`set-version planet` deploys the latest completed planet run.

The command:

1. Lists completed planet versions with `rclone lsf`, looking for:

   ```text
   areas/planet/{version}/done
   ```

2. Sorts the completed versions.
3. Selects the latest version.
4. Reads the currently deployed version with `rclone cat` from:

   ```text
   remote:ofm-assets/deployed_versions/planet.txt
   ```

5. If the latest completed version is already deployed, exits without changes.
6. Otherwise writes the selected version to:

   ```text
   remote:ofm-assets/deployed_versions/planet.txt
   ```

linux_host servers use this deployed version file to decide which planet version to download and mount.

## Host transition coordination

The delay between the Sunday build and Tuesday publication coordinates normal releases. Automatic linux_host replicas prefetch the newest completed run while they continue to serve the active version. Publication changes only the shared deployed-version file. Each healthy host then activates the prefetched version during its next once-per-minute sync, after the image is verified, mounted, and included in a tested nginx configuration.

A delayed build that completes inside the Tuesday window is deployed without prefetch. Hosts keep serving the old version while they download it.

## Public bucket indexes

The tilegen host maintains public index files for the R2 buckets:

- <https://btrfs.openfreemap.com/files.txt>
- <https://btrfs.openfreemap.com/dirs.txt>
- <https://assets.openfreemap.com/files.txt>
- <https://assets.openfreemap.com/dirs.txt>

The hourly `make-indexes` cron refreshes indexes for both buckets. The planet build job also refreshes the `ofm-btrfs` index after a successful upload.

## Bucket retention

`purge-versions` deletes old runs from the `ofm-btrfs` bucket, with the same rule for every area. It keeps:

- the deployed version
- the last 4 complete runs
- the first complete run of each of the last 6 months with runs

It deletes every other complete run, and incomplete runs (no `done` file) older than 7 days. Then it rebuilds the `ofm-btrfs` indexes.

The Wednesday run follows the Tuesday planet deploy. Purging is safe at any time: linux_host only uses the deployed version and the newest complete run, both always kept, and an upload in progress is younger than 7 days.

A planet run is about 360 GB (MBTiles ~105 GB, Btrfs ~165 GB, PMTiles ~90 GB), so the planet retention needs about 3.5 TB of R2 storage. Monaco runs are negligible.

Preview what would be deleted:

```bash
cd /data/ofm/src && sudo -u ofm env PYTHONUNBUFFERED=1 ./tilegen/scripts/tilegen.py purge-versions --dry-run
```

## Observed full-planet runtime

Latest investigated run: `20260526_232801_pt`

- Started: `2026-05-26 23:28:01 UTC`
- Finished: `2026-05-27 14:46:50 UTC`
- Total wall time: about **15h 18m 49s**

Approximate step breakdown:

| Step                                          | Approx duration |
| --------------------------------------------- | --------------: |
| Planetiler generation                         |  **5h 22m 12s** |
| MBTiles metadata/checksum/upload              |    **~20m 51s** |
| Btrfs image creation + checksum               | **~7h 04m 30s** |
| Btrfs upload                                  |    **~34m 00s** |
| Gzip Btrfs + checksum + upload                |    **~26m 19s** |
| PMTiles create/verify/checksum                | **~1h 12m 48s** |
| PMTiles upload                                |    **~18m 04s** |
| Final small-file upload / done marker / index |         **~4s** |

Planetiler internal breakdown for that run:

| Planetiler substep    |       Duration |
| --------------------- | -------------: |
| download              |    **18m 47s** |
| wikidata              |    **19m 28s** |
| osm_pass1             |    **10m 11s** |
| osm_pass2             | **2h 08m 41s** |
| sort                  |    **11m 04s** |
| archive/write MBTiles | **2h 11m 12s** |
| overall               | **5h 22m 12s** |
