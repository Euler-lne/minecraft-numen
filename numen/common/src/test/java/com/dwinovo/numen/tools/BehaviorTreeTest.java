package com.dwinovo.numen.tools;

import com.dwinovo.numen.script.ScriptCatalog;
import com.dwinovo.numen.script.ScriptEngine;
import com.dwinovo.numen.script.ScriptRun;
import com.dwinovo.numen.script.ScriptType;
import com.google.gson.JsonElement;
import com.dwinovo.numen.script.JsonValues;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/** The shipped module runs in the production sandbox, including API suspension and failed receipts. */
class BehaviorTreeTest {
    static final String MODULE;
    static {
        try (var in = BehaviorTreeTest.class.getResourceAsStream("/numen/modules/numen/bt.lua")) {
            MODULE = new String(java.util.Objects.requireNonNull(in).readAllBytes(), StandardCharsets.UTF_8);
        } catch (java.io.IOException e) { throw new java.io.UncheckedIOException(e); }
    }
    static final ScriptCatalog CATALOG = new ScriptCatalog(Map.of("test.world", Map.of("act",
            new ScriptCatalog.Function(1, java.util.Set.of(), ScriptCatalog.Kind.VALUE, ScriptType.BOOLEAN, null))),
            new ScriptCatalog.ModuleSource() {
                public String code(String name) { return name.equals("numen.bt") ? MODULE : null; }
                public List<String> names() { return List.of("numen.bt"); }
            }, Map.of());

    static ScriptRun run(String code) { return ScriptEngine.IN_USE.start("bt-test", code, CATALOG, text -> {}); }
    static JsonElement value(String code) {
        ScriptRun.Done done = assertInstanceOf(ScriptRun.Done.class, run(code).start());
        assertTrue(done.ok(), () -> String.valueOf(done.error()));
        return JsonValues.toJson(done.value());
    }
    static final String SETUP = """
            local plan = {id='gather', revision=1, root={id='root',type='sequence',children={
              {id='a',type='action',skill='work',after='done',args={name='a'}},
              {id='b',type='action',skill='work',after='done',args={name='b'}}}}}
            local board = {calls=0, completed={}}
            local bindings = {skills={work=function(a,b)
              b.calls=b.calls+1; b.completed[a.name]=true; return a.name
            end}, checks={done=function(a,b) return b.completed[a.name] == true end}}
            """;

    @Test void sequenceCallsLeavesOnceAndReportsActualProgress() {
        var r=value(SETUP+"local r=numen.bt.run(plan,bindings,{board=board}); return {r=r,calls=board.calls}").getAsJsonObject();
        assertEquals("success",r.getAsJsonObject("r").get("status").getAsString());
        assertEquals(2,r.get("calls").getAsInt());
        assertEquals(4,r.getAsJsonObject("r").getAsJsonArray("trace").size());
    }
    @Test void selectorFallsThroughAFalseConditionWithoutInventingAnAction() {
        var r=value("""
                local n=0
                local p={id='p',revision=1,root={id='s',type='selector',children={
                  {id='c',type='condition',check='has'}, {id='a',type='action',skill='gather'}}}}
                local r=numen.bt.run(p,{checks={has=function() return false end},
                  skills={gather=function() n=n+1 end}})
                return {status=r.status,n=n}
                """).getAsJsonObject();
        assertEquals("success",r.get("status").getAsString());assertEquals(1,r.get("n").getAsInt());
    }
    @Test void preconditionFailureHasNoWorldSideEffects() {
        var r=value(SETUP+"""
                plan.root.children[1].before='ready'
                bindings.checks.ready=function() return false end
                local r=numen.bt.run(plan,bindings,{board=board})
                return {reason=r.reason,calls=board.calls}
                """).getAsJsonObject();
        assertEquals("precondition",r.get("reason").getAsString());assertEquals(0,r.get("calls").getAsInt());
    }
    @Test void postconditionFailureStopsBeforeTheNextActionAndBlocksReplay() {
        var r=value(SETUP+"""
                bindings.checks.done=function() return false end
                local r=numen.bt.run(plan,bindings,{board=board})
                local resumed=numen.bt.run(plan,bindings,{board=board,journal=r.journal})
                return {reason=resumed.reason,calls=board.calls,status=resumed.status}
                """).getAsJsonObject();
        assertEquals("postcondition",r.get("reason").getAsString());assertEquals(1,r.get("calls").getAsInt());
        assertEquals("needs_supervision",r.get("status").getAsString());
    }
    @Test void aFailedActionDoesNotTriggerAnAlternativeWorldAction() {
        var r=value("""
                local calls=0
                local p={id='p',revision=1,root={id='root',type='selector',children={
                  {id='a',type='action',skill='work'}, {id='b',type='action',skill='work'}}}}
                local bindings={skills={work=function() calls=calls+1; raise('failed','partial work') end}}
                local r=numen.bt.run(p,bindings)
                return {calls=calls,r=r}
                """).getAsJsonObject();
        assertEquals(1,r.get("calls").getAsInt());
        assertEquals("action_error",r.getAsJsonObject("r").get("reason").getAsString());
        assertTrue(r.toString().contains("partial work"));
    }
    @Test void boundedSegmentsResumeOnlyConfirmedActions() {
        var r=value(SETUP+"""
                local first=numen.bt.run(plan,bindings,{board=board,max_actions=1})
                local second=numen.bt.run(plan,bindings,{board=board,journal=first.journal})
                return {first=first.status,second=second.status,calls=board.calls}
                """).getAsJsonObject();
        assertEquals("needs_supervision",r.get("first").getAsString());
        assertEquals("success",r.get("second").getAsString());assertEquals(2,r.get("calls").getAsInt());
    }
    @Test void changedWorldNeverReplaysACompletedButNowInvalidAction() {
        var r=value(SETUP+"""
                local first=numen.bt.run(plan,bindings,{board=board,max_actions=1})
                board.completed.a=false
                local second=numen.bt.run(plan,bindings,{board=board,journal=first.journal})
                return {reason=second.reason,calls=board.calls}
                """).getAsJsonObject();
        assertEquals("resume_unconfirmed",r.get("reason").getAsString());assertEquals(1,r.get("calls").getAsInt());
    }
    @Test void aCompletedLeafWithoutAConfirmationCannotBeResumed() {
        var r=value(SETUP+"""
                plan.root.children[1].after=nil
                local first=numen.bt.run(plan,bindings,{board=board,max_actions=1})
                local second=numen.bt.run(plan,bindings,{board=board,journal=first.journal})
                return second.reason
                """);
        assertEquals("resume_unconfirmed",r.getAsString());
    }
    @Test void checkpointNeedsExplicitAcknowledgement() {
        var r=value(SETUP+"""
                table.insert(plan.root.children,2,{id='review',type='checkpoint'})
                local first=numen.bt.run(plan,bindings,{board=board})
                local waiting=numen.bt.run(plan,bindings,{board=board,journal=first.journal})
                local next=numen.bt.run(plan,bindings,{board=board,journal=waiting.journal,resume_checkpoint='review'})
                return {waiting=waiting.reason,next=next.status,calls=board.calls}
                """).getAsJsonObject();
        assertEquals("checkpoint",r.get("waiting").getAsString());assertEquals("success",r.get("next").getAsString());
        assertEquals(2,r.get("calls").getAsInt());
    }
    @ParameterizedTest @ValueSource(strings={"plan.revision=2", "plan.root.children[2].args.name='different'"})
    void stalePlansAreRejectedBeforeAnotherAction(String change) {
        ScriptRun.Done d=assertInstanceOf(ScriptRun.Done.class,run(SETUP+"""
                local first=numen.bt.run(plan,bindings,{board=board,max_actions=1})
                %s
                return numen.bt.run(plan,bindings,{board=board,journal=first.journal})
                """.formatted(change)).start());
        assertFalse(d.ok());assertTrue(String.valueOf(d.error()).contains("different plan/revision"));
    }
    @ParameterizedTest @ValueSource(strings={
            "plan.root.children[2].id='a'", "plan.root.children[2].skill='missing'",
            "plan.root.children[2].type='parallel'", "plan.root.children[1].unexpected=true",
            "plan.root.children[1].args=plan", "plan.root.children={}",
            "plan.root.children[1].before='missing'", "plan.root.children[1].args={x=function() end}"})
    void validatesTheWholePlanBeforeAnyAction(String broken) {
        var r=value(SETUP+broken+"\n"+"""
                local ok=pcall(numen.bt.run,plan,bindings,{board=board})
                return {ok=ok,calls=board.calls}
                """).getAsJsonObject();
        assertFalse(r.get("ok").getAsBoolean());assertEquals(0,r.get("calls").getAsInt());
    }
    @Test void checksMustReturnBooleans() {
        ScriptRun.Done d=assertInstanceOf(ScriptRun.Done.class,run(SETUP+"""
                bindings.checks.done=function() return 'yes' end
                return numen.bt.run(plan,bindings,{board=board})
                """).start());
        assertFalse(d.ok());assertTrue(String.valueOf(d.error()).contains("must return boolean"));
    }
    @ParameterizedTest @ValueSource(strings={"false", "0", "65", "1.5", "'8'"})
    void invalidActionBudgetsAreRejectedBeforeWork(String budget) {
        var r=value(SETUP+"local ok=pcall(numen.bt.run,plan,bindings,{board=board,max_actions="+budget+"}); return {ok=ok,calls=board.calls}").getAsJsonObject();
        assertFalse(r.get("ok").getAsBoolean());assertEquals(0,r.get("calls").getAsInt());
    }
    @Test void aResumedSelectorCannotSwitchToAnUnreviewedBranch() {
        var r=value("""
                local ready=true
                local calls=0
                local p={id='p',revision=1,root={id='s',type='selector',children={
                  {id='branch',type='sequence',children={{id='c',type='condition',check='ready'},
                    {id='review',type='checkpoint'}}}, {id='a',type='action',skill='work'}}}}
                local bindings={checks={ready=function() return ready end},skills={work=function() calls=calls+1 end}}
                local first=numen.bt.run(p,bindings)
                ready=false
                local second=numen.bt.run(p,bindings,{journal=first.journal,resume_checkpoint='review'})
                return {reason=second.reason,calls=calls}
                """).getAsJsonObject();
        assertEquals("branch_invalidated",r.get("reason").getAsString());assertEquals(0,r.get("calls").getAsInt());
    }
    @Test void callbacksCannotRewriteTheOriginalPlanArguments() {
        var r=value(SETUP+"""
                bindings.skills.work=function(a,b) b.completed[a.name]=true; a.name='rewritten' end
                local r=numen.bt.run(plan,bindings,{board=board})
                return {status=r.status,name=plan.root.children[1].args.name}
                """).getAsJsonObject();
        assertEquals("success",r.get("status").getAsString());assertEquals("a",r.get("name").getAsString());
    }
    @Test void actionWaitsOnTheExistingApiContinuationInsteadOfPollingOrLaunchingTwice() {
        ScriptRun r=run(SETUP+"""
                bindings.skills.work=function(a,b) return test.world.act(a.name) end
                bindings.checks.done=function() return true end
                return numen.bt.run(plan,bindings)
                """);
        var a=assertInstanceOf(ScriptRun.Call.class,r.start());assertEquals(List.of("a"),a.args());
        var b=assertInstanceOf(ScriptRun.Call.class,r.resume(ScriptRun.Result.ok(true)));assertEquals(List.of("b"),b.args());
        var d=assertInstanceOf(ScriptRun.Done.class,r.resume(ScriptRun.Result.ok(true)));assertTrue(d.ok());
    }
    @Test void aPermissionFailureIsReportedAndNeverTriedThroughASecondLeaf() {
        ScriptRun r=run(SETUP+"""
                bindings.skills.work=function(a,b) return test.world.act(a.name) end
                return numen.bt.run(plan,bindings)
                """);
        assertInstanceOf(ScriptRun.Call.class,r.start());
        var d=assertInstanceOf(ScriptRun.Done.class,r.resume(ScriptRun.Result.failed(
                ScriptRun.failure("denied","permission denied",null,null,null))));
        assertTrue(d.ok());var result=JsonValues.toJson(d.value()).getAsJsonObject();
        assertEquals("needs_supervision",result.get("status").getAsString());assertTrue(result.toString().contains("permission denied"));
    }
}
