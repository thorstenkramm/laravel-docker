<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('e2e_records', function (Blueprint $table) {
            $table->string('name')->primary();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('e2e_records');
    }
};
