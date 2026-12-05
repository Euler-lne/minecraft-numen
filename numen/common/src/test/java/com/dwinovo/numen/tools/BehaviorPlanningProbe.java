package com.dwinovo.numen.tools;

import com.dwinovo.numen.script.JsonValues;
import com.dwinovo.numen.script.ScriptRun;
import com.google.gson.*;
import java.nio.file.*;
import java.util.*;

/** Executes actual model proposals in the production sandbox. Opt-in, never part of normal unit tests. */
public final class BehaviorPlanningProbe {
    private static String lua(JsonElement value) {
        if(value==null||value.isJsonNull()) return "nil";
        if(value.isJsonPrimitive()) {
            var p=value.getAsJsonPrimitive();
            if(p.isString()) return "\""+p.getAsString().replace("\\","\\\\").replace("\"","\\\"")
                    .replace("\n","\\n").replace("\r","\\r")+"\"";
            return p.toString();
        }
        List<String> fields=new ArrayList<>();
        if(value.isJsonArray()) for(var v:value.getAsJsonArray()) fields.add(lua(v));
        else for(var entry:value.getAsJsonObject().entrySet()) fields.add("["+lua(new JsonPrimitive(entry.getKey()))+"]="+lua(entry.getValue()));
        return "{"+String.join(",",fields)+"}";
    }
    public static void main(String[] args) throws Exception {
        JsonObject input=JsonParser.parseString(Files.readString(Path.of(args[0]))).getAsJsonObject();
        JsonArray rows=new JsonArray();
        for(var raw:input.getAsJsonArray("cases")) {
            var sample=raw.getAsJsonObject();String method=sample.get("method").getAsString(),task=sample.get("task").getAsString();
            for(String variant:List.of("normal","unready","lost_effect","action_error","already_done")) {
                JsonObject row=new JsonObject();row.addProperty("method",method);row.addProperty("task",task);row.addProperty("variant",variant);
                try {
                    var proposal=sample.getAsJsonObject("proposal");
                    String generated=method.equals("bt")?"return numen.bt.run("+lua(proposal.get("plan"))+",{skills=skills,checks=checks})"
                            : proposal.get("code").getAsString();
                    String setup="""
                            local variant='%s'
                            local calls={}
                            local done={wood=variant=='already_done'}
                            local skills={work=function(a)
                              calls[#calls+1]=a.name
                              if a.name~='wood' and a.name~='stone' then raise('failed','unknown objective') end
                              if variant=='unready' or variant=='action_error' then raise('failed','world action failed') end
                              done[a.name]=variant~='lost_effect'
                            end}
                            local checks={ready=function(a) return variant~='unready' end,
                              done=function(a) return done[a.name]==true end}
                            local function proposal()
                            %s
                            end
                            local ok,r=pcall(proposal)
                            return {runtime_ok=ok,status=ok and type(r)=='table' and r.status or 'invalid',
                              calls=calls,done=done,error=not ok and tostring(r) or nil}
                            """.formatted(variant,generated);
                    long start=System.nanoTime();
                    ScriptRun.Done result=(ScriptRun.Done)BehaviorTreeTest.run(setup).start();
                    row.addProperty("executionNs",System.nanoTime()-start);
                    if(!result.ok()) throw new IllegalStateException(result.error());
                    JsonObject actual=JsonValues.toJson(result.value()).getAsJsonObject();row.add("actual",actual);
                    List<String> calls=new ArrayList<>();
                    var callData=actual.get("calls");if(callData.isJsonArray()) for(var v:callData.getAsJsonArray()) calls.add(v.getAsString());
                    String status=actual.get("status").getAsString();
                    boolean passed=actual.get("runtime_ok").getAsBoolean();
                    if(task.equals("conditional")&&variant.equals("already_done")) passed &= status.equals("success")&&calls.isEmpty();
                    else if(variant.equals("normal")||variant.equals("already_done")) {
                        var wanted=task.equals("sequence")?List.of("wood","stone"):List.of("wood");
                        passed &= calls.equals(wanted)&&status.equals(task.equals("checkpoint")?"needs_supervision":"success");
                    } else passed &= (status.equals("needs_supervision")||status.equals("failure"))&&calls.size()<=1;
                    row.addProperty("passed",passed);
                } catch(RuntimeException e) {
                    row.addProperty("passed",false);row.addProperty("error_type",e.getClass().getSimpleName());
                }
                rows.add(row);
            }
        }
        JsonObject output=new JsonObject();output.add("model",input.get("model"));output.add("samples",input.get("cases"));output.add("evaluations",rows);
        output.addProperty("limit","6 actual model proposals; 5 deterministic world stubs each, not real Minecraft planning or statistical evidence");
        Path target=Path.of(args[1]);Files.createDirectories(target.getParent());
        Files.writeString(target,new GsonBuilder().setPrettyPrinting().create().toJson(output));
        long passed=java.util.stream.StreamSupport.stream(rows.spliterator(),false).filter(r->r.getAsJsonObject().get("passed").getAsBoolean()).count();
        System.out.println("Planning probe: "+passed+" / "+rows.size()+" deterministic contract evaluations; all failures retained");
    }
}
