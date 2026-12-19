<?php

use Illuminate\Support\Facades\Schedule;

Schedule::call(function () {
    file_put_contents(storage_path('app/scheduler.txt'), (string) time());
})->everySecond();
