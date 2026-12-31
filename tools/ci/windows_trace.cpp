// Diagnostic helper for the CI smoke process only. Print the first access
// violation without handling it. Do not generate a dump or export user data.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dbghelp.h>
#include <cstdio>

static LONG WINAPI report(EXCEPTION_POINTERS* exception)
{
    static LONG reported = 0;
    if (exception->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION ||
        InterlockedExchange(&reported, 1))
        return EXCEPTION_CONTINUE_SEARCH;

    auto process = GetCurrentProcess();
    auto context = *exception->ContextRecord;
    STACKFRAME64 frame{};
    frame.AddrPC = {context.Rip, 0, AddrModeFlat};
    frame.AddrStack = {context.Rsp, 0, AddrModeFlat};
    frame.AddrFrame = {context.Rbp, 0, AddrModeFlat};
    std::fputs("Windows access violation, native stack:\n", stderr);
    for (int index = 0; index < 32 && frame.AddrPC.Offset; ++index)
    {
        const auto pc = frame.AddrPC.Offset;
        alignas(SYMBOL_INFO) char buffer[sizeof(SYMBOL_INFO) + MAX_SYM_NAME]{};
        auto symbol = reinterpret_cast<SYMBOL_INFO*>(buffer);
        symbol->SizeOfStruct = sizeof(SYMBOL_INFO);
        symbol->MaxNameLen = MAX_SYM_NAME;
        IMAGEHLP_LINE64 line{};
        line.SizeOfStruct = sizeof(line);
        DWORD displacement = 0;
        std::fprintf(stderr, "  #%d %s", index,
                     SymFromAddr(process, pc, nullptr, symbol) ? symbol->Name : "?");
        if (SymGetLineFromAddr64(process, pc, &displacement, &line))
            std::fprintf(stderr, " (%s:%lu)", line.FileName, line.LineNumber);
        std::fputc('\n', stderr);
        if (!StackWalk64(IMAGE_FILE_MACHINE_AMD64, process, GetCurrentThread(),
                         &frame, &context, nullptr, SymFunctionTableAccess64,
                         SymGetModuleBase64, nullptr))
            break;
    }
    std::fflush(stderr);
    return EXCEPTION_CONTINUE_SEARCH;
}

extern "C" __declspec(dllexport) int enable_trace(const wchar_t* symbols)
{
    SymSetOptions(SYMOPT_LOAD_LINES | SYMOPT_UNDNAME | SYMOPT_FAIL_CRITICAL_ERRORS |
                  SYMOPT_NO_PROMPTS | SYMOPT_DEFERRED_LOADS);
    return SymInitializeW(GetCurrentProcess(), symbols, TRUE) &&
           AddVectoredExceptionHandler(1, report) != nullptr;
}
