%global debug_package %{nil}
%global __strip /bin/true
%global __os_install_post %{nil}
%define _build_id_links none

Name: verstehen
Version: %{verstehen_version}
Release: 1%{?dist}
Summary: A local learning app with an AI tutor
License: AGPL-3.0-only
BuildArch: x86_64
AutoReqProv: no
Requires: glibc, zlib-ng-compat, libglvnd-glx, libglvnd-egl, libwayland-client, libxcb, nss, libxkbcommon, libxkbcommon-x11, fontconfig, libdrm, mesa-libgbm, alsa-lib, krb5-libs, libXcomposite, libXdamage, libXrandr, libXtst, libxkbfile, libxshmfence, dbus-libs, at-spi2-core, xcb-util-cursor, xcb-util-image, xcb-util-keysyms, xcb-util-renderutil, xcb-util-wm

%description
A local learning app with an AI tutor.

%install
install -d %{buildroot}/usr/lib/verstehen/server-bundle %{buildroot}/usr/bin
cp -a %{verstehen_root}/backend/dist/verstehen/. %{buildroot}/usr/lib/verstehen/
cp -a %{verstehen_root}/backend/dist/server-bundle/. %{buildroot}/usr/lib/verstehen/server-bundle/
ln -s /usr/lib/verstehen/verstehen %{buildroot}/usr/bin/verstehen
install -Dm644 %{verstehen_root}/packaging/verstehen.desktop %{buildroot}/usr/share/applications/verstehen.desktop
for size in 32 128 256; do
  install -Dm644 %{verstehen_root}/packaging/icons/${size}x${size}.png \
    %{buildroot}/usr/share/icons/hicolor/${size}x${size}/apps/verstehen.png
done

%files
/usr/lib/verstehen
/usr/bin/verstehen
/usr/share/applications/verstehen.desktop
/usr/share/icons/hicolor/*/apps/verstehen.png
