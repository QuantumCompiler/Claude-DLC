// Hidden acceptance test for bench task llama-size-suffix. Added only at check time.
#include "arg.h"
#include "common.h"

#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

static int failures = 0;

static bool parse(std::vector<std::string> args, common_params & params) {
    // LLAMA_EXAMPLE_COMMON requires a model path; the file is never opened by the parser.
    args.insert(args.begin(), {"binary_name", "-m", "model.gguf"});
    std::vector<char *> argv;
    for (auto & a : args) argv.push_back(a.data());
    return common_params_parse((int) argv.size(), argv.data(), params, LLAMA_EXAMPLE_COMMON);
}

#define EXPECT(cond, what) do { if (!(cond)) { fprintf(stderr, "FAIL: %s\n", what); failures++; } else { printf("ok: %s\n", what); } } while (0)

int main() {
    struct { const char * flag; const char * value; long expect; int which; } good[] = {
        {"-c", "8K", 8192, 0}, {"-c", "32k", 32768, 0}, {"-c", "1M", 1048576, 0},
        {"-c", "4096", 4096, 0}, {"-c", "0", 0, 0},
        {"-b", "2K", 2048, 1}, {"-ub", "1k", 1024, 2},
    };
    for (auto & g : good) {
        common_params p;
        bool ok = parse({g.flag, g.value}, p);
        long got = g.which == 0 ? (long) p.n_ctx : g.which == 1 ? (long) p.n_batch : (long) p.n_ubatch;
        std::string what = std::string(g.flag) + " " + g.value + " -> " + std::to_string(g.expect);
        EXPECT(ok && got == g.expect, what.c_str());
    }
    for (const char * bad : {"8X", "1.5K", "K", "8KB", ""}) {
        common_params p;
        std::string what = std::string("-c '") + bad + "' rejected";
        EXPECT(!parse({"-c", bad}, p), what.c_str());
    }
#ifndef _WIN32
    {
        common_params p;
        setenv("LLAMA_ARG_CTX_SIZE", "16K", 1);
        bool ok = parse({}, p);
        EXPECT(ok && p.n_ctx == 16384, "LLAMA_ARG_CTX_SIZE=16K -> 16384");
        unsetenv("LLAMA_ARG_CTX_SIZE");
    }
    {
        common_params p;
        setenv("LLAMA_ARG_BATCH", "bogus", 1);
        EXPECT(!parse({}, p), "LLAMA_ARG_BATCH=bogus rejected");
        unsetenv("LLAMA_ARG_BATCH");
    }
#endif
    if (failures) { fprintf(stderr, "%d failure(s)\n", failures); return 1; }
    printf("all size-suffix checks passed\n");
    return 0;
}
