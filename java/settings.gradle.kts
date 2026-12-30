plugins {
    // Downloads JDK 25 when the machine does not have it.
    id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0"
}

rootProject.name = "macro-regime-trader"

include("engine", "bench")
