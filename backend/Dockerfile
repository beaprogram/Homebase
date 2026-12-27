FROM maven:3.9.9-eclipse-temurin-21-alpine AS builder
WORKDIR /app
COPY .mvn ./.mvn
COPY pom.xml .
RUN mvn dependency:go-offline -B
COPY src ./src
RUN mvn package -DskipTests -B

FROM eclipse-temurin:21-jre-alpine
WORKDIR /app
COPY --from=builder /app/target/*.jar /build/app.jar
# Unpack the jar and record the classes that a start loads, so later starts read them from an archive
# (class data sharing). The training run uses the in-memory demo profile and exits before serving.
# If the archive does not fit the JVM that runs it, Java ignores it and starts without it.
RUN java -Djarmode=tools -jar /build/app.jar extract --destination . \
 && rm -r /build \
 && JWT_SECRET=used-only-for-the-training-run-of-this-image-build SPRING_PROFILES_ACTIVE=demo \
    java -XX:+UseSerialGC -XX:ArchiveClassesAtExit=app.jsa -Dspring.context.exit=onRefresh -jar app.jar
# Compile with the fast compiler only. At 0.1 CPU this halves the start and costs peak speed that the demo never needs.
# Set JDK_JAVA_OPTIONS to an empty value to get the full compiler back.
ENV JDK_JAVA_OPTIONS="-XX:TieredStopAtLevel=1"
EXPOSE 8080
ENTRYPOINT ["java", "-XX:SharedArchiveFile=app.jsa", "-jar", "app.jar"]
