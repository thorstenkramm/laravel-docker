<?php

$pdo = new PDO('mysql:unix_socket=/run/mysqld/mysqld.sock', 'root', '', [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
]);
$database = getenv('MYSQL_DATABASE'); // Validated by entrypoint before initialization.
$user = $pdo->quote(getenv('MYSQL_USER'));
$password = $pdo->quote(getenv('MYSQL_PASSWORD'));
$rootPassword = $pdo->quote(getenv('MYSQL_ROOT_PASSWORD'));
$pdo->exec("CREATE DATABASE `$database` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci");
$pdo->exec("CREATE USER $user@'%' IDENTIFIED BY $password");
$pdo->exec("GRANT ALL PRIVILEGES ON `$database`.* TO $user@'%'");
$pdo->exec("ALTER USER 'root'@'localhost' IDENTIFIED BY $rootPassword");
