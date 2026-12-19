# Hand-written manifests

The sources of the `mapper-*` outputs in `../aapt2_outputs/`, which the tests of the static mapper
read (ADR-0047). They were recorded with aapt2 2.20 (build-tools 36.1.0) and the platform
android-36:

```bash
aapt2 compile --dir res -o /tmp/res.zip
aapt2 link -I "$ANDROID_HOME/platforms/android-36/android.jar" --manifest components.xml \
    -o /tmp/components.apk /tmp/res.zip
aapt2 dump xmltree /tmp/components.apk --file AndroidManifest.xml > ../aapt2_outputs/mapper-components.txt
aapt2 dump resources /tmp/components.apk > ../aapt2_outputs/mapper-components-resources.txt
```

The other manifests are linked the same way, without `res`.
