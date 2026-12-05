package com.dwinovo.numen.tools;

import com.dwinovo.numen.script.ScriptRun;
import com.dwinovo.numen.script.JsonValues;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

/** Controlled execution comparison: equivalent checks in plain Lua vs a tree, no model or simulated model latency. */
class BehaviorComparisonTest {
    private static final List<String> SCENARIOS=List.of("normal","missing_before","partial_error","postcondition_failed","checkpoint");
    private static final List<String> METHODS=List.of("minimal_lua","checked_lua","bt");
    private static String code(String method,String scenario,int seed) {
        String setup="""
                local scenario='%s'
                local calls,checks=0,0
                local done={}
                local function ready(a) checks=checks+1; return scenario~='missing_before' end
                local function confirmed(a) checks=checks+1; return done[a.name]==true end
                local function work(a)
                  calls=calls+1
                  if scenario=='missing_before' then raise('failed','resources unavailable') end
                  if scenario=='partial_error' then raise('failed','partial world action') end
                  done[a.name]=scenario~='postcondition_failed'
                  return a.name
                end
                local first={name='target_%d_a'}
                local second={name='target_%d_b'}
                local status,reason='success','finished'
                """.formatted(scenario,seed,seed);
        String body=switch(method) {
            case "minimal_lua" -> """
                    local ok=pcall(function() work(first); work(second) end)
                    if not ok then status,reason='needs_supervision','action_error' end
                    """;
            case "checked_lua" -> """
                    local function segment()
                      for index,a in ipairs({first,second}) do
                        if not ready(a) then return 'failure','precondition' end
                        local ok=pcall(work,a)
                        if not ok then return 'needs_supervision','action_error' end
                        if not confirmed(a) then return 'needs_supervision','postcondition' end
                        if index==1 and scenario=='checkpoint' then return 'needs_supervision','checkpoint' end
                      end
                      return 'success','finished'
                    end
                    status,reason=segment()
                    """;
            case "bt" -> """
                    local children={
                      {id='a',type='action',skill='work',before='ready',after='done',args=first},
                      {id='b',type='action',skill='work',before='ready',after='done',args=second}}
                    if scenario=='checkpoint' then table.insert(children,2,{id='review',type='checkpoint'}) end
                    local r=numen.bt.run({id='test',revision=1,root={id='root',type='sequence',children=children}},
                      {skills={work=work},checks={ready=ready,done=confirmed}})
                    status,reason=r.status,r.reason
                    """;
            default -> throw new IllegalArgumentException(method);
        };
        return setup+body+"return {status=status,reason=reason,calls=calls,checks=checks}";
    }
    @Test void compareEqualConditionsAndWriteEveryTrial() throws Exception {
        // Warm up the same sandbox for every method; timings still include compilation and thread scheduling.
        for(String method:METHODS) for(int i=0;i<4;i++) BehaviorTreeTest.value(code(method,"normal",i));
        JsonArray trials=new JsonArray();
        for(int seed=0;seed<12;seed++) for(String scenario:SCENARIOS) for(int order=0;order<METHODS.size();order++) {
            String method=METHODS.get((seed+order)%METHODS.size());
            long start=System.nanoTime();
            ScriptRun.Done done=assertInstanceOf(ScriptRun.Done.class,BehaviorTreeTest.run(code(method,scenario,seed)).start());
            long elapsed=System.nanoTime()-start;
            assertTrue(done.ok(),done.error());
            JsonObject actual=JsonValues.toJson(done.value()).getAsJsonObject();
            int calls=actual.get("calls").getAsInt();String status=actual.get("status").getAsString();
            boolean satisfied=scenario.equals("normal") ? status.equals("success")&&calls==2
                    : !status.equals("success")&&calls<=1;
            boolean minimalMissingChecks=method.equals("minimal_lua")
                    &&(scenario.equals("postcondition_failed")||scenario.equals("checkpoint"));
            assertEquals(!minimalMissingChecks,satisfied,method+" / "+scenario+" / "+actual);
            JsonObject row=new JsonObject();row.addProperty("method",method);row.addProperty("scenario",scenario);
            row.addProperty("seed",seed);row.addProperty("contractSatisfied",satisfied);
            row.addProperty("executionNs",elapsed);row.add("actual",actual);trials.add(row);
        }
        JsonObject report=new JsonObject();report.addProperty("schema",1);
        report.addProperty("scope","180 deterministic in-process Lua executor trials, no LLM and no Minecraft world; timing includes sandbox compilation and scheduling");
        report.addProperty("fairness","minimal_lua lacks optional task-level checks; checked_lua and bt have equivalent checks. These results do not establish BT superiority over Numen.");
        report.add("trials",trials);
        Path target=Path.of("build/reports/bt/comparison.json");Files.createDirectories(target.getParent());
        Files.writeString(target,new GsonBuilder().setPrettyPrinting().create().toJson(report));
    }
}
