# One4All snap

Files:

- `snap/snapcraft.yaml`: core24, strict confinement, `gnome` extension, `home` plug.
- `snap/gui/one4all.desktop`: launcher entry (copy of `packaging/one4all.desktop`).
- `snap/gui/icon.png`: 256x256 icon.
- `snap/local/one4all-launch`: launcher that sets PYTHONPATH, puts PySide6's
  bundled Qt libraries and plugins ahead of staged system Qt, and points
  `ONE4ALL_DATA_DIR` at `~/Pictures/One4All` in the real home folder
  (snapd remaps HOME to `~/snap/one4all/<rev>`). If only `~/Pictures/SnagPak`
  exists, that folder is used in place.

## Build on Ubuntu 24.04 (or newer) with LXD

    sudo snap install snapcraft --classic
    sudo snap install lxd && sudo lxd init --auto
    snapcraft pack
    sudo snap install --dangerous ./one4all_4.0.0_amd64.snap
    one4all --version

Or build on GitHub: run the "Snap" workflow (Actions tab, "Snap", "Run workflow")
and download the `one4all-snap` artifact.

## Publish (after registering the name "one4all")

Manual upload from Ubuntu:

    snapcraft login
    snapcraft upload --release=edge one4all_4.0.0_amd64.snap

GitHub Actions publishing: export credentials limited to this snap and store them
as the repository secret `SNAPCRAFT_STORE_CREDENTIALS`:

    snapcraft export-login --snaps=one4all --acls=package_access,package_push,package_update,package_release exported.txt

Then add this step after the build step in `.github/workflows/snap.yml`:

    - uses: snapcore/action-publish@v1
      env:
        SNAPCRAFT_STORE_CREDENTIALS: ${{ secrets.SNAPCRAFT_STORE_CREDENTIALS }}
      with:
        snap: ${{ steps.build.outputs.snap }}
        release: edge

## Notes

- GNOME Print Screen: the in-app shortcut setup binds `/snap/bin/one4all --capture region`.
  If it cannot write GNOME settings from inside the snap, set the custom shortcut
  manually to `/snap/bin/one4all --capture region`.
- Screenshots use the XDG Desktop Portal over QtDBus. The portal exports the
  screenshot through the document portal for sandboxed apps.
