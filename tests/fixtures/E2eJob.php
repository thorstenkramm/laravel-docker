<?php

namespace App\Jobs;

use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;

class E2eJob implements ShouldQueue
{
    use Queueable;

    public function handle(): void
    {
        file_put_contents(storage_path('app/job.txt'), 'processed by Redis queue worker');
    }
}
