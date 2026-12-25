FROM nginx:1.30.9-alpine
COPY nginx.conf /etc/nginx/nginx.conf
COPY dist/ /usr/share/nginx/html/
USER nginx
ENTRYPOINT ["nginx", "-g", "daemon off;"]
