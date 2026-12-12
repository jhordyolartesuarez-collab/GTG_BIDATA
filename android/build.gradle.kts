// App Android de GTG.BIDATA: abre la página app.gtgbidata.org a pantalla completa (docs/APP_ANDROID.md).
// Sin código propio: todo sale de la biblioteca de Google para páginas instalables.
plugins { id("com.android.application") version "8.13.0" }

android {
    namespace = "com.gtg.bidata"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.gtg.bidata" // nunca cambiarlo: el celular la vería como otra app
        minSdk = 26
        targetSdk = 36
        versionCode = (System.getenv("VERSION_CODE") ?: "1").toInt()
        versionName = "1.0"
    }
    signingConfigs {
        create("gtg") {
            storeFile = System.getenv("APK_CLAVE")?.let { file(it) }
            storeType = "pkcs12"
            storePassword = System.getenv("APK_CLAVE_PASSWORD")
            keyAlias = "gtg"
            keyPassword = System.getenv("APK_CLAVE_PASSWORD")
        }
    }
    buildTypes { release { signingConfig = signingConfigs.getByName("gtg") } }
}

dependencies { implementation("com.google.androidbrowserhelper:androidbrowserhelper:2.8.0") }
