using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the Dash atom and the dash input share one
/// dash gate (IDashProvider.TryDash) in every controller variant that
/// implements the provider, and the dash's i-frames reach damage: the
/// Player's Health refuses each hit while they run, through the ReadInvincible
/// delegate the generated GameContext points at the dash provider on its own
/// object. On the base templates the dash set a flag nothing read, so a dash
/// refused no hit, and a dash-only aircraft did not compile (CS0103: the dash
/// routine moved a CharacterController and read move input the aircraft does
/// not have). This test is hand-written; every runtime class it drives (one
/// Dash* dasher per dash variant with the dash ability alone; DashProvider;
/// GuardHealth and the GameContext whose bridge wires it; the SprintBehavior
/// that hosts the lowered Dash atom; one Block* blocker for the other-contract
/// refusal) is emitted by tools/generate_firing_provider_acceptance.py from
/// production templates. Each case advances real Play Mode frames, at a fixed
/// frame time, and asserts the frame count moved.</summary>
public sealed class DashProviderPlayModeTests
{
    private const string RefusalPrefix = "[atom.Dash] the dash provider refused the dash: ";
    private const string NoProviderError =
        "[atom.Dash] no IDashProvider on the Player: compose a controller with the dash ability";
    // The ControllerSchema defaults the acceptance dashers keep (dash_force,
    // dash_i_frames, dash_cooldown) and the template's dash window.
    private const float Force = 12f;
    private const float IFrames = 0.15f;
    private const float Cooldown = 1f;
    private const float Window = 0.15f;
    // GuardHealth: the health schema's 100 HP, no invulnerability window.
    private const float FullHealth = 100f;
    private const float Hit = 10f;
    // A fixed frame time. A batchmode frame lasts ~30 µs, so the window, the
    // i-frames and the cooldown are walked frame by frame at a known step,
    // and a CharacterController's per-frame Move clears its minMoveDistance.
    private const float Frame = 0.02f;

    /// <summary>One dash-only dasher per variant that implements
    /// IDashProvider. The Python suite (tests/test_dash_provider.py) pins
    /// this list to the acceptance generator's dash_variants(), so a variant
    /// cannot be added to one and not the other.</summary>
    private static readonly string[] Dashers =
    {
        "DashFirstPerson", "DashThirdPerson", "DashTopDown",
        "Dash2dPlatformer", "Dash2dTopdown", "Dash2dFighting", "DashPlatformer25d",
        "DashFlying", "DashSwimming", "DashClimbing", "DashAircraft", "DashFighting",
    };

    private readonly List<GameObject> _spawned = new List<GameObject>();

    [SetUp]
    public void SetUp()
    {
        Assert.IsNull(GameObject.FindWithTag("Player"), "A previous Player survived teardown.");
        Time.captureDeltaTime = Frame;
    }

    [UnityTearDown]
    public IEnumerator TearDown()
    {
        Time.captureDeltaTime = 0f;
        foreach (GameObject instance in _spawned)
            if (instance != null) Object.Destroy(instance);
        _spawned.Clear();
        yield return null;
    }

    private MonoBehaviour SpawnPlayer(string controllerClass)
    {
        System.Type type = System.Type.GetType(controllerClass + ", FiringProvider.Runtime");
        Assert.IsNotNull(type, "The acceptance generator emitted no " + controllerClass + ".");
        var player = new GameObject("Player") { tag = "Player" };
        _spawned.Add(player);
        // Awake runs here: the variant's own body.
        var controller = (MonoBehaviour)player.AddComponent(type);
        // Update reads hardware input, which batchmode cannot drive. The test
        // calls the gate exactly as the dash input and the atom do.
        controller.enabled = false;
        // No gravity: only the dash moves the body. A 2D body is made
        // kinematic for that; the aircraft's Rigidbody stays dynamic, as its
        // Awake leaves it (no gravity, no thrust while disabled), because its
        // jink is a velocity the physics step integrates.
        var body2d = player.GetComponent<Rigidbody2D>();
        if (body2d != null) body2d.bodyType = RigidbodyType2D.Kinematic;
        var body = player.GetComponent<Rigidbody>();
        if (body != null)
        {
            Assert.IsFalse(body.isKinematic, controllerClass + "'s Awake made its body kinematic.");
            Assert.IsFalse(body.useGravity, controllerClass + "'s Awake left gravity on.");
        }
        return controller;
    }

    private GuardHealth SpawnBystander()
    {
        var bystander = new GameObject("Bystander");
        _spawned.Add(bystander);
        return bystander.AddComponent<GuardHealth>();
    }

    /// <summary>The generated GameContext, added after the actors it wires,
    /// as the scene has them before its Start runs the bridges.</summary>
    private void SpawnContext()
    {
        var context = new GameObject("_GameContext");
        _spawned.Add(context);
        context.AddComponent<GameContext>();
    }

    /// <summary>Spawns the generated SprintBehavior, which runs
    /// entities[Feint].atoms ([Dash, Despawn self]) once from Start, as
    /// EntitySpawner's AddComponent would.</summary>
    private GameObject SpawnSprint()
    {
        var host = new GameObject("Sprint_0");
        _spawned.Add(host);
        host.AddComponent<SprintBehavior>();
        return host;
    }

    /// <summary>A refused Dash started nothing, so its step waits for
    /// nothing: the host despawns at once.</summary>
    private IEnumerator RunRefusedDashAtom()
    {
        GameObject host = SpawnSprint();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "A refused Dash still held its step.");
    }

    private static IEnumerator WaitWhileDashing(IDashProvider provider)
    {
        float deadline = Time.time + Window + 5f;
        while (provider.IsDashing && Time.time < deadline)
            yield return null;
        Assert.IsFalse(provider.IsDashing, "The dash never ended.");
    }

    private static IEnumerator WaitForDespawn(GameObject host)
    {
        float deadline = Time.time + Window + 5f;
        while (host != null && Time.time < deadline)
            yield return null;
        Assert.IsTrue(host == null, "SprintBehavior never despawned its host.");
    }

    private static void AssertHealth(GuardHealth health, float expected, string message)
    {
        Assert.AreEqual(expected, health.CurrentHealth, 0.001f, message);
    }

    [UnityTest]
    public IEnumerator DashAtomAndInputShareOneGate(
        [ValueSource(nameof(Dashers))] string dasherClass)
    {
        int startFrame = Time.frameCount;
        MonoBehaviour dasher = SpawnPlayer(dasherClass);
        IDashProvider provider = DashProviders.ForPlayer();
        Assert.AreSame(dasher, provider, "The Player's dash provider is not the " + dasherClass + ".");
        // The dash contract stands alone: a dasher with no attack or guard is
        // none of the other providers.
        Assert.IsFalse(dasher is IFiringProvider, dasherClass + " implements IFiringProvider.");
        Assert.IsFalse(dasher is IGrenadeProvider, dasherClass + " implements IGrenadeProvider.");
        Assert.IsFalse(dasher is IMeleeProvider, dasherClass + " implements IMeleeProvider.");
        Assert.IsFalse(dasher is IPrimaryAttackProvider,
            dasherClass + " implements IPrimaryAttackProvider.");
        Assert.IsFalse(dasher is ISecondaryAttackProvider,
            dasherClass + " implements ISecondaryAttackProvider.");
        Assert.IsFalse(dasher is IBlockProvider, dasherClass + " implements IBlockProvider.");

        GuardHealth health = dasher.gameObject.AddComponent<GuardHealth>();
        GuardHealth bystander = SpawnBystander();
        SpawnContext();
        yield return null;
        // GameContext wired the Player's Health to its own dash provider, and
        // nothing to an actor with none; a dasher has no guard to wire.
        Assert.IsNotNull(health.ReadInvincible, "GameContext did not wire the Player's i-frames.");
        Assert.IsNull(bystander.ReadInvincible,
            "GameContext wired i-frames to an actor with no dash provider.");
        Assert.IsNull(health.ReadGuard, "GameContext wired a guard to a Player that cannot block.");

        // Standing, a hit lands whole.
        Assert.IsFalse(provider.IsDashing, "The dasher was dashing before anything asked.");
        Assert.IsFalse(provider.IsInvincible, "The i-frames ran before anything started them.");
        health.TakeDamage(Hit);
        float expected = FullHealth - Hit;
        AssertHealth(health, expected, "A hit with no dash did not land whole.");

        // Through the gate the Q key calls, a dash starts: its i-frames
        // refuse a hit on this actor only, and a second dash is refused.
        Vector3 before = dasher.transform.position;
        float startedAt = Time.time;
        Assert.AreEqual(DashResult.Started, provider.TryDash());
        Assert.IsTrue(provider.IsDashing, "TryDash started no dash.");
        Assert.IsTrue(provider.IsInvincible, "TryDash started no i-frames.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the i-frames of " + dasherClass + ".");
        bystander.TakeDamage(Hit);
        AssertHealth(bystander, FullHealth - Hit, "The Player's i-frames shielded another actor.");
        Assert.AreEqual(DashResult.Dashing, provider.TryDash());
        yield return null;
        Assert.IsTrue(provider.IsInvincible, "The i-frames ended after one frame.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the i-frames a frame later.");

        // The window ends no sooner than the i-frames, and the body moved.
        yield return WaitWhileDashing(provider);
        Assert.GreaterOrEqual(Time.time - startedAt, IFrames - 0.0001f, "The dash ended early.");
        Assert.IsFalse(provider.IsInvincible, "The i-frames outlived the dash.");
        yield return null;
        yield return null;
        float moved = Vector3.Distance(dasher.transform.position, before);
        Assert.GreaterOrEqual(moved, Force * Window * 0.5f,
            "The dash of " + dasherClass + " moved its body " + moved + " m.");
        // A dynamic body's jink is taken back off once the dash's movement ends.
        var dynamicBody = dasher.GetComponent<Rigidbody>();
        if (dynamicBody != null)
            Assert.Less(dynamicBody.linearVelocity.magnitude, 0.01f,
                "The jink of " + dasherClass + " was never taken back off.");
        health.TakeDamage(Hit);
        expected -= Hit;
        AssertHealth(health, expected, "A hit after the i-frames did not land whole.");

        // The cooldown runs from the dash's start: the gate and the atom are
        // refused out loud, and the refused atom waits for nothing.
        Assert.Less(Time.time - startedAt, Cooldown, "The cooldown elapsed before it was checked.");
        Assert.AreEqual(DashResult.CoolingDown, provider.TryDash());
        LogAssert.Expect(LogType.Warning, RefusalPrefix + DashResult.CoolingDown);
        yield return RunRefusedDashAtom();
        Assert.IsFalse(provider.IsDashing, "A refused dash started one.");

        // Once it has elapsed, the atom dashs through the same gate, and its
        // step lasts as long as the dash: the host despawns only after it.
        while (Time.time < startedAt + Cooldown + Frame)
            yield return null;
        float atomAt = Time.time;
        GameObject sprint = SpawnSprint();
        yield return null;
        Assert.IsTrue(sprint != null, "The Dash step ended before its dash.");
        Assert.IsTrue(provider.IsDashing, "The Dash atom started no dash.");
        Assert.IsTrue(provider.IsInvincible, "The Dash atom started no i-frames.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the atom's i-frames.");
        yield return WaitForDespawn(sprint);
        Assert.IsFalse(provider.IsDashing, "The Dash step ended before its dash.");
        Assert.GreaterOrEqual(Time.time - atomAt, IFrames - 0.0001f, "The Dash step ended early.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("DASH_PROVIDER_VARIANT_PASS dasher=" + dasherClass
                  + " results=Started,Dashing,CoolingDown moved=" + moved.ToString("F2")
                  + " health=" + health.CurrentHealth + " bystander=" + bystander.CurrentHealth
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudDashRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(DashProviders.ForPlayer());
        Assert.IsFalse(DashProviders.PlayerDashing());
        Assert.AreEqual(DashResult.NoProvider, DashProviders.DashPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedDashAtom();

        // A Player that blocks, with a Health: the block provider is not the
        // dash provider, and GameContext wires no i-frames to its Health.
        string blocker = "Block" + Dashers[0].Substring("Dash".Length);
        MonoBehaviour player = SpawnPlayer(blocker);
        GuardHealth health = player.gameObject.AddComponent<GuardHealth>();
        SpawnContext();
        yield return null;
        Assert.IsNull(DashProviders.ForPlayer(), blocker + " answered as a dash provider.");
        Assert.IsNull(health.ReadInvincible, "GameContext wired i-frames to a Player that cannot dash.");
        Assert.AreEqual(DashResult.NoProvider, DashProviders.DashPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedDashAtom();
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth - Hit, "A Player that cannot dash refused a hit.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("DASH_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}
