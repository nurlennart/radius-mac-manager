#!/bin/sh
set -eu

: "${DB_HOST:=mariadb}"
: "${DB_PORT:=3306}"
: "${DB_NAME:=radius}"
: "${DB_USER:=radius}"
: "${DB_PASSWORD:=radiuspass}"

export DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD

envsubst '${DB_HOST} ${DB_PORT} ${DB_NAME} ${DB_USER} ${DB_PASSWORD}' \
    < /etc/freeradius/mods-available/sql.template \
    > /etc/freeradius/mods-available/sql

exec "$@"
