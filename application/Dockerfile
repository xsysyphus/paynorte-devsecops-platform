# syntax=docker/dockerfile:1.17
# Os testes rodam antes, no CI. Esta imagem só compila e empacota o mesmo commit.
FROM docker.io/library/maven:3.9-eclipse-temurin-25@sha256:93b8a14ea2f412782e4e842651273b4d903e35cc496284f178fbbe2d67d00976 AS build
WORKDIR /build
COPY pom.xml .
RUN --mount=type=cache,target=/root/.m2 mvn -q -B -ntp dependency:go-offline -DexcludeArtifactIds=embedded-postgres
COPY src/main src/main
RUN --mount=type=cache,target=/root/.m2 mvn -q -B -ntp package -Dmaven.test.skip=true -Djacoco.skip=true \
  && java -Djarmode=tools -jar target/payments-api.jar extract --layers --launcher --destination extracted

# Distroless: sem shell nem gerenciador de pacotes. A variante nonroot usa o UID 65532.
FROM gcr.io/distroless/java25-debian13:nonroot@sha256:4618e7a1a1f5177222985347e1ffd503076f6be5837b89c8fd02800bd8551bde
WORKDIR /app
# das camadas que menos mudam para as que mais mudam: um commit comum reenvia só a última
COPY --from=build /build/extracted/dependencies/ ./
COPY --from=build /build/extracted/spring-boot-loader/ ./
COPY --from=build /build/extracted/snapshot-dependencies/ ./
COPY --from=build /build/extracted/application/ ./

# O heap fica em 60% do limite. Os 40% restantes são para metaspace, código compilado, pilhas e memória direta,
# que também contam no limite do container: um heap de 75% em 512 MiB é uma causa comum de OOMKilled.
# SerialGC: com 1 CPU e heap pequeno, gasta menos memória que o G1. ExitOnOutOfMemoryError: reinicia o
# processo em vez de manter no ar uma JVM degradada. Não há heap dump: ele teria dados de clientes.
# As opções ficam no comando: com JDK_JAVA_OPTIONS, a JVM escreve um aviso que não é JSON no começo do log.
USER 65532:65532
EXPOSE 8080 8081
ENTRYPOINT ["java", "-XX:+UseContainerSupport", "-XX:InitialRAMPercentage=30", "-XX:MaxRAMPercentage=60", \
  "-XX:MaxMetaspaceSize=128m", "-XX:ReservedCodeCacheSize=48m", "-XX:MaxDirectMemorySize=32m", "-XX:+UseSerialGC", \
  "-XX:+UseCompactObjectHeaders", "-XX:+ExitOnOutOfMemoryError", "-XX:-HeapDumpOnOutOfMemoryError", \
  "org.springframework.boot.loader.launch.JarLauncher"]
