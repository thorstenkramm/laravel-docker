<?php

use App\Jobs\E2eJob;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Mail;
use Illuminate\Support\Facades\Route;
use Spatie\Browsershot\Browsershot;

Route::get('/e2e/identity', fn () => ['uid' => posix_geteuid(), 'gid' => posix_getegid()]);

Route::get('/e2e/pdf', function () {
    $path = storage_path('app/e2e.pdf');
    Browsershot::html('<!doctype html><meta charset="utf-8"><h1>Laravel PDF E2E</h1><p>Grüße aus Chromium — €</p>')
        ->setChromePath(getenv('PUPPETEER_EXECUTABLE_PATH'))
        ->noSandbox()
        ->addChromiumArguments(['disable-dev-shm-usage'])
        ->format('A4')
        ->savePdf($path);

    return response()->file($path, ['Content-Type' => 'application/pdf']);
});

Route::get('/e2e/write', function () {
    DB::table('e2e_records')->insertOrIgnore(['name' => 'persisted']);
    Cache::put('e2e-cache', 'cached', 600);
    file_put_contents(storage_path('app/http-owner.txt'), 'created by PHP-FPM');
    Mail::raw('Laravel end-to-end mail body', function ($message) {
        $message->to('e2e@example.test')->subject('Laravel E2E');
    });
    E2eJob::dispatch();

    return ['database' => DB::table('e2e_records')->count(), 'cache' => Cache::get('e2e-cache')];
});

Route::get('/e2e/read', fn () => [
    'database' => DB::table('e2e_records')->count(),
    'cache' => Cache::get('e2e-cache'),
    'job' => file_exists(storage_path('app/job.txt')),
    'scheduler' => file_exists(storage_path('app/scheduler.txt')),
]);
