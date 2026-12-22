/* Dedicated process: the host's Python, Tcl and HDF5 ABIs are independent.
 * The reader builds its usual Tcl commands, with the wire protocol replacing
 * only the VMD GUI. No shell or general-purpose Tcl console on stdin. */
#include <stdio.h>
#include <tcl.h>
#ifdef _WIN32
#include <locale.h>
#endif

extern int Cndb_Init(Tcl_Interp *);

int main(int argc, char **argv) {
#ifdef _WIN32
    setlocale(LC_CTYPE, ".UTF8");
    _set_fmode(_O_BINARY);
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    Tcl_FindExecutable(argv[0]);
    Tcl_Interp *interp = Tcl_CreateInterp();
    int failed = Cndb_Init(interp) != TCL_OK ||
                 Tcl_EvalEx(interp, "::viewer::serve", -1, TCL_EVAL_GLOBAL) != TCL_OK;
    if (failed) fprintf(stderr, "CNDB worker: %s\n", Tcl_GetStringResult(interp));
    Tcl_DeleteInterp(interp);
    Tcl_Finalize();
    return failed;
}
