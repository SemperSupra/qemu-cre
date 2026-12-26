// Ghidra headless postScript for the ghidra-candidate RDTE job.
// Lists every function in the imported program and decompiles main.
// Output goes to the analyzeHeadless console log, which the job
// captures as its function-listing / decompile-snippet artifact.
//@category CraftCRE.RDTE

import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;

public class ListFuncs extends GhidraScript {

    @Override
    public void run() throws Exception {
        println("=== FUNCTIONS ===");
        FunctionIterator it =
            currentProgram.getFunctionManager().getFunctions(true);
        Function mainFn = null;
        int count = 0;
        while (it.hasNext()) {
            Function f = it.next();
            count++;
            println("FUNC " + f.getName() + " @ " + f.getEntryPoint());
            if (f.getName().equals("main")) {
                mainFn = f;
            }
        }
        println("=== FUNCTION_COUNT " + count + " ===");
        if (mainFn != null) {
            DecompInterface di = new DecompInterface();
            di.openProgram(currentProgram);
            DecompileResults res = di.decompileFunction(mainFn, 60, monitor);
            println("=== DECOMPILE main ===");
            if (res != null && res.getDecompiledFunction() != null) {
                println(res.getDecompiledFunction().getC());
            } else {
                println("DECOMPILE_FAILED");
            }
            di.dispose();
        } else {
            println("MAIN_NOT_FOUND");
        }
    }
}
