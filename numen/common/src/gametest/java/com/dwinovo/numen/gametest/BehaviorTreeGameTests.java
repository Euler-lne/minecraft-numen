package com.dwinovo.numen.gametest;

import com.dwinovo.numen.api.entity.CompanionFactory;
import com.dwinovo.numen.api.task.CompanionTickDispatcher;
import net.minecraft.core.BlockPos;
import net.minecraft.gametest.framework.GameTest;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.world.level.block.Blocks;

import static com.dwinovo.numen.gametest.GameTestKit.*;

/** Task trees go through the production script/receipt/body path, not a separate actuator. */
public class BehaviorTreeGameTests {
    private static String plan(BlockPos a, BlockPos b) {
        return """
                local plan={id='clear_two',revision=1,root={id='root',type='sequence',children={
                  {id='a',type='action',skill='clear',after='air',args={pos=%s}},
                  {id='b',type='action',skill='clear',after='air',args={pos=%s}}}}}
                local bindings={skills={clear=function(a) numen.build.place({{name='air',pos=a.pos}}) end},
                  checks={air=function(a) return numen.scan.block(a.pos).is_air end}}
                """.formatted(xyz(a),xyz(b));
    }

    @GameTest(template="floor16", timeoutTicks=200, batch="numen_scripts")
    public static void tree_waits_for_real_body_results_and_checks_effects(GameTestHelper h) {
        var her=spawnAt(h,"BT_actual",new BlockPos(2,2,2),true);
        var a=h.absolutePos(new BlockPos(4,2,2));var b=h.absolutePos(new BlockPos(2,2,4));
        h.getLevel().setBlockAndUpdate(a,Blocks.STONE.defaultBlockState());
        h.getLevel().setBlockAndUpdate(b,Blocks.STONE.defaultBlockState());
        var call=programCall(plan(a,b)+"return numen.bt.run(plan,bindings)");var r=round(h,her,call);
        succeedWhen(h,()->{
            h.assertTrue(r.hasSettled(),"tree is not finished");
            String msg=com.google.gson.JsonParser.parseString(r.result(call)).getAsJsonObject().get("message").getAsString();
            h.assertTrue(msg.startsWith("ok · 4 calls"),msg);
            h.assertTrue(msg.contains("success"),msg);
            h.assertTrue(h.getLevel().getBlockState(a).isAir()&&h.getLevel().getBlockState(b).isAir(),"missing actual effect");
            CompanionFactory.despawn(h.getLevel().getServer(),her);
        });
    }

    @GameTest(template="floor16", timeoutTicks=200, batch="numen_scripts")
    public static void native_lua_baseline_clears_the_same_two_targets(GameTestHelper h) {
        var her=spawnAt(h,"BT_baseline",new BlockPos(2,2,2),true);
        var a=h.absolutePos(new BlockPos(4,2,2));var b=h.absolutePos(new BlockPos(2,2,4));
        h.getLevel().setBlockAndUpdate(a,Blocks.STONE.defaultBlockState());
        h.getLevel().setBlockAndUpdate(b,Blocks.STONE.defaultBlockState());
        var call=programCall("numen.build.place({{name='air',pos="+xyz(a)+"}})\n"
                +"numen.build.place({{name='air',pos="+xyz(b)+"}})");var r=round(h,her,call);
        succeedWhen(h,()->{
            h.assertTrue(r.hasSettled(),"native Lua is not finished");
            h.assertTrue(com.google.gson.JsonParser.parseString(r.result(call)).getAsJsonObject().get("success").getAsBoolean(),r.result(call));
            h.assertTrue(h.getLevel().getBlockState(a).isAir()&&h.getLevel().getBlockState(b).isAir(),"missing native effect");
            CompanionFactory.despawn(h.getLevel().getServer(),her);
        });
    }

    @GameTest(template="floor16", timeoutTicks=200, batch="numen_scripts")
    public static void checkpoint_returns_to_supervision_before_next_world_action(GameTestHelper h) {
        var her=spawnAt(h,"BT_checkpoint",new BlockPos(2,2,2),true);
        var a=h.absolutePos(new BlockPos(4,2,2));var b=h.absolutePos(new BlockPos(2,2,4));
        h.getLevel().setBlockAndUpdate(a,Blocks.STONE.defaultBlockState());
        h.getLevel().setBlockAndUpdate(b,Blocks.STONE.defaultBlockState());
        var call=programCall(plan(a,b)+"""
                table.insert(plan.root.children,2,{id='review',type='checkpoint'})
                return numen.bt.run(plan,bindings)
                """);var r=round(h,her,call);
        succeedWhen(h,()->{
            h.assertTrue(r.hasSettled(),"checkpoint not returned");
            h.assertTrue(r.result(call).contains("needs_supervision"),r.result(call));
            h.assertTrue(h.getLevel().getBlockState(a).isAir()&&h.getLevel().getBlockState(b).is(Blocks.STONE),"ran past supervision");
            CompanionFactory.despawn(h.getLevel().getServer(),her);
        });
    }

    @GameTest(template="floor16", timeoutTicks=200, batch="numen_scripts")
    public static void completed_action_is_reconfirmed_without_duplicate_world_execution(GameTestHelper h) {
        var her=spawnAt(h,"BT_resume",new BlockPos(2,2,2),true);
        var a=h.absolutePos(new BlockPos(4,2,2));var b=h.absolutePos(new BlockPos(2,2,4));
        h.getLevel().setBlockAndUpdate(a,Blocks.STONE.defaultBlockState());
        h.getLevel().setBlockAndUpdate(b,Blocks.STONE.defaultBlockState());
        var call=programCall(plan(a,b)+"""
                local first=numen.bt.run(plan,bindings,{max_actions=1})
                return numen.bt.run(plan,bindings,{journal=first.journal})
                """);var r=round(h,her,call);
        succeedWhen(h,()->{
            h.assertTrue(r.hasSettled(),"resume not finished");
            String msg=com.google.gson.JsonParser.parseString(r.result(call)).getAsJsonObject().get("message").getAsString();
            h.assertTrue(msg.startsWith("ok · 5 calls"),"expected 2 world actions + 3 checks: "+msg);
            h.assertTrue(msg.contains("success"),msg);
            h.assertTrue(h.getLevel().getBlockState(a).isAir()&&h.getLevel().getBlockState(b).isAir(),"resume did not finish");
            CompanionFactory.despawn(h.getLevel().getServer(),her);
        });
    }

    @GameTest(template="floor16", timeoutTicks=200, batch="numen_scripts")
    public static void owner_stop_cancels_a_running_tree_via_the_existing_program_path(GameTestHelper h) {
        var her=spawnAt(h,"BT_stop",new BlockPos(2,2,2),false);
        var kept=h.absolutePos(new BlockPos(4,2,2));var far=h.absolutePos(new BlockPos(13,2,13));
        h.getLevel().setBlockAndUpdate(kept,Blocks.STONE.defaultBlockState());
        var call=programCall("""
                local p={id='stop',revision=1,root={id='root',type='sequence',children={
                  {id='walk',type='action',skill='walk'}, {id='clear',type='action',skill='clear'}}}}
                return numen.bt.run(p,{skills={
                  walk=function() numen.move.walk({x=%d,z=%d}) end,
                  clear=function() numen.build.place({{name='air',pos=%s}}) end}})
                """.formatted(far.getX(),far.getZ(),xyz(kept)));var r=round(h,her,call);
        steps(h).thenWaitUntil(()->h.assertTrue(CompanionTickDispatcher.currentTaskFor(her.getUUID())!=null,"walk not started"))
                .thenExecute(r::ownerStops)
                .thenWaitUntil(()->h.assertTrue(r.programReceipt()!=null,"stop not reported"))
                .thenExecute(()->{
                    h.assertTrue(CompanionTickDispatcher.currentTaskFor(her.getUUID())==null,"body still running");
                    h.assertTrue(h.getLevel().getBlockState(kept).is(Blocks.STONE),"tree ran after cancellation");
                    CompanionFactory.despawn(h.getLevel().getServer(),her);
                }).thenSucceed();
    }
}
