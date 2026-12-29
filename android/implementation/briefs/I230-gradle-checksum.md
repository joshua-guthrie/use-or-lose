# I230 — Verify the Gradle wrapper download against its official checksum

**Issue:** [#230](https://github.com/joshua-guthrie/use-or-lose/issues/230), SEC-009. **Base:** `origin/release/1.4.1` at `930ebf973afa0cf5378c55ee73ed22863a920fb5`. PR target: `release/1.4.1`. **Risk:** R3, build supply chain. Land before #229.

**Exact allowlist:** Worker: no implementation paths; evidence only `android/qa/reports/I230.md`, `android/implementation/passdowns/I230.md`. Coordinator: `android/gradle/wrapper/gradle-wrapper.properties`, insert exactly one key below `distributionUrl`. Independent reviewer: `android/reviews/code/I230.md`.

```diff
 distributionUrl=https\://services.gradle.org/distributions/gradle-8.14.3-bin.zip
+distributionSha256Sum=bd71102213493060956ec229d946beee57158dbd89d0e62b91bca0fa2c5f3531
```

The URL is [Gradle 8.14.3 binary-only ZIP](https://services.gradle.org/distributions/gradle-8.14.3-bin.zip), not the all ZIP or the wrapper JAR. Gradle's [published checksum list](https://gradle.org/release-checksums/) labels this the **8.14.3 Binary-only (-bin) ZIP Checksum**; the [official `.sha256` sidecar](https://services.gradle.org/distributions/gradle-8.14.3-bin.zip.sha256) returned the same 64 hex digits. No Gradle version, wrapper script/JAR, other property, toolchain or docs change.

## Candidate proof

Run from the repository root with a real network path to the vendor. Use a disk-backed scratch directory in `$HOME` (not `/tmp`); clean it after preserving the receipts. The test fixture is the actual candidate `android/gradlew`, wrapper JAR and wrapper properties. The negative fixture changes only the checksum in a scratch copy to 64 zeros; never commit that copy. Give each run a separate, previously empty `GRADLE_USER_HOME`, since the wrapper does not revalidate an already installed distribution.

```bash
set -eu
export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
root=$(mktemp -d "$HOME/i230-gradle-check.XXXXXXXX")
for k in good bad; do
  mkdir -p "$root/$k/gradle/wrapper" "$root/$k-home"
  cp -p android/gradlew "$root/$k/"
  cp android/gradle/wrapper/gradle-wrapper.{jar,properties} "$root/$k/gradle/wrapper/"
done
sed -i 's/^distributionSha256Sum=.*/distributionSha256Sum=0000000000000000000000000000000000000000000000000000000000000000/' \
  "$root/bad/gradle/wrapper/gradle-wrapper.properties"
GRADLE_USER_HOME="$root/good-home" /tmp/opencode/build-wait.sh \
  "$root/good/gradlew" --version >"$root/good.log" 2>&1
grep -F 'Gradle 8.14.3' "$root/good.log"
rc=0
GRADLE_USER_HOME="$root/bad-home" /tmp/opencode/build-wait.sh \
  "$root/bad/gradlew" --version >"$root/bad.log" 2>&1 || rc=$?
test "$rc" -ne 0
grep -F 'Verification of Gradle distribution failed' "$root/bad.log"
grep -Fi 'bd71102213493060956ec229d946beee57158dbd89d0e62b91bca0fa2c5f3531' "$root/bad.log"
```

Require both logs to show the same actual fresh download URL. The failure log must identify the checksum mismatch (expected zeros and actual official digest), not a timeout or Java/tool error. Prove that the normal Android CI job `android (build, test, lint)` passes at the same SHA; no device test is required for this unchanged distribution. Record the candidate SHA, exact URL, expected/actual hashes, exit statuses, JDK, wrapper JAR hash and CI link. If the vendor value or URL differs, stop and re-pin via the planner rather than using a mirror or accepting an unknown archive.

**Backward-compatibility risk:** Same official bits; altered or corrupt downloads now fail early. Previously cached distributions need not be re-downloaded just because the checksum is pinned and are not used as proof. No owner decision beyond normal approval unless the distribution source/version must change.
