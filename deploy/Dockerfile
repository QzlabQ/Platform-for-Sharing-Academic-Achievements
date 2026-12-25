FROM eclipse-temurin:21.0.13.1_2-jre-jammy
WORKDIR /app
COPY app.jar /app/app.jar
USER 10001:10001
ENTRYPOINT ["java", "-Duser.home=/app", "-jar", "/app/app.jar"]
