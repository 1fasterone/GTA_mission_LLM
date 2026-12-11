using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the Dodge atom and the dodge input share one
/// dodge gate (IDodgeProvider.TryDodge) in every controller variant that
/// implements the provider, and the dodge's i-frames reach damage: the
/// Player's Health refuses each hit while they run, through the ReadInvincible
/// delegate the generated GameContext points at the dodge provider on its own
/// object. On the base templates the dodge set a flag nothing read, so a dodge
/// refused no hit, and a dodge-only aircraft did not compile (CS0103: the dodge
/// routine moved a CharacterController and read move input the aircraft does
/// not have). This test is hand-written; every runtime class it drives (one
/// Dodge* dodger per dodge variant with the dodge ability alone; DodgeProvider;
/// GuardHealth and the GameContext whose bridge wires it; the FeintBehavior
/// that hosts the lowered Dodge atom; one Block* blocker for the other-contract
/// refusal) is emitted by tools/generate_firing_provider_acceptance.py from
/// production templates. Each case advances real Play Mode frames, at a fixed
/// frame time, and asserts the frame count moved.</summary>
public sealed class DodgeProviderPlayModeTests
{
    private const string RefusalPrefix = "[atom.Dodge] the dodge provider refused the dodge: ";
    private const string NoProviderError =
        "[atom.Dodge] no IDodgeProvider on the Player: compose a controller with the dodge ability";
    // The ControllerSchema defaults the acceptance dodgers keep (dodge_force,
    // dodge_i_frames, dodge_cooldown) and the template's dash window.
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

    /// <summary>One dodge-only dodger per variant that implements
    /// IDodgeProvider. The Python suite (tests/test_dodge_provider.py) pins
    /// this list to the acceptance generator's dodge_variants(), so a variant
    /// cannot be added to one and not the other.</summary>
    private static readonly string[] Dodgers =
    {
        "DodgeFirstPerson", "DodgeThirdPerson", "DodgeTopDown",
        "Dodge2dPlatformer", "Dodge2dTopdown", "Dodge2dFighting", "DodgePlatformer25d",
        "DodgeFlying", "DodgeSwimming", "DodgeClimbing", "DodgeAircraft", "DodgeFighting",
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
        // calls the gate exactly as the dodge input and the atom do.
        controller.enabled = false;
        // No gravity: only the dodge moves the body. A 2D body is made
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

    /// <summary>Spawns the generated FeintBehavior, which runs
    /// entities[Feint].atoms ([Dodge, Despawn self]) once from Start, as
    /// EntitySpawner's AddComponent would.</summary>
    private GameObject SpawnFeint()
    {
        var host = new GameObject("Feint_0");
        _spawned.Add(host);
        host.AddComponent<FeintBehavior>();
        return host;
    }

    /// <summary>A refused Dodge started nothing, so its step waits for
    /// nothing: the host despawns at once.</summary>
    private IEnumerator RunRefusedDodgeAtom()
    {
        GameObject host = SpawnFeint();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "A refused Dodge still held its step.");
    }

    private static IEnumerator WaitWhileDodging(IDodgeProvider provider)
    {
        float deadline = Time.time + Window + 5f;
        while (provider.IsDodging && Time.time < deadline)
            yield return null;
        Assert.IsFalse(provider.IsDodging, "The dodge never ended.");
    }

    private static IEnumerator WaitForDespawn(GameObject host)
    {
        float deadline = Time.time + Window + 5f;
        while (host != null && Time.time < deadline)
            yield return null;
        Assert.IsTrue(host == null, "FeintBehavior never despawned its host.");
    }

    private static void AssertHealth(GuardHealth health, float expected, string message)
    {
        Assert.AreEqual(expected, health.CurrentHealth, 0.001f, message);
    }

    [UnityTest]
    public IEnumerator DodgeAtomAndInputShareOneGate(
        [ValueSource(nameof(Dodgers))] string dodgerClass)
    {
        int startFrame = Time.frameCount;
        MonoBehaviour dodger = SpawnPlayer(dodgerClass);
        IDodgeProvider provider = DodgeProviders.ForPlayer();
        Assert.AreSame(dodger, provider, "The Player's dodge provider is not the " + dodgerClass + ".");
        // The dodge contract stands alone: a dodger with no attack or guard is
        // none of the other providers.
        Assert.IsFalse(dodger is IFiringProvider, dodgerClass + " implements IFiringProvider.");
        Assert.IsFalse(dodger is IGrenadeProvider, dodgerClass + " implements IGrenadeProvider.");
        Assert.IsFalse(dodger is IMeleeProvider, dodgerClass + " implements IMeleeProvider.");
        Assert.IsFalse(dodger is IPrimaryAttackProvider,
            dodgerClass + " implements IPrimaryAttackProvider.");
        Assert.IsFalse(dodger is ISecondaryAttackProvider,
            dodgerClass + " implements ISecondaryAttackProvider.");
        Assert.IsFalse(dodger is IBlockProvider, dodgerClass + " implements IBlockProvider.");

        GuardHealth health = dodger.gameObject.AddComponent<GuardHealth>();
        GuardHealth bystander = SpawnBystander();
        SpawnContext();
        yield return null;
        // GameContext wired the Player's Health to its own dodge provider, and
        // nothing to an actor with none; a dodger has no guard to wire.
        Assert.IsNotNull(health.ReadInvincible, "GameContext did not wire the Player's i-frames.");
        Assert.IsNull(bystander.ReadInvincible,
            "GameContext wired i-frames to an actor with no dodge provider.");
        Assert.IsNull(health.ReadGuard, "GameContext wired a guard to a Player that cannot block.");

        // Standing, a hit lands whole.
        Assert.IsFalse(provider.IsDodging, "The dodger was dodging before anything asked.");
        Assert.IsFalse(provider.IsInvincible, "The i-frames ran before anything started them.");
        health.TakeDamage(Hit);
        float expected = FullHealth - Hit;
        AssertHealth(health, expected, "A hit with no dodge did not land whole.");

        // Through the gate the Q key calls, a dodge starts: its i-frames
        // refuse a hit on this actor only, and a second dodge is refused.
        Vector3 before = dodger.transform.position;
        float startedAt = Time.time;
        Assert.AreEqual(DodgeResult.Started, provider.TryDodge());
        Assert.IsTrue(provider.IsDodging, "TryDodge started no dodge.");
        Assert.IsTrue(provider.IsInvincible, "TryDodge started no i-frames.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the i-frames of " + dodgerClass + ".");
        bystander.TakeDamage(Hit);
        AssertHealth(bystander, FullHealth - Hit, "The Player's i-frames shielded another actor.");
        Assert.AreEqual(DodgeResult.Dodging, provider.TryDodge());
        yield return null;
        Assert.IsTrue(provider.IsInvincible, "The i-frames ended after one frame.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the i-frames a frame later.");

        // The window ends no sooner than the i-frames, and the body moved.
        yield return WaitWhileDodging(provider);
        Assert.GreaterOrEqual(Time.time - startedAt, IFrames - 0.0001f, "The dodge ended early.");
        Assert.IsFalse(provider.IsInvincible, "The i-frames outlived the dodge.");
        yield return null;
        yield return null;
        float moved = Vector3.Distance(dodger.transform.position, before);
        Assert.GreaterOrEqual(moved, Force * Window * 0.5f,
            "The dodge of " + dodgerClass + " moved its body " + moved + " m.");
        // A dynamic body's jink is taken back off once the dodge's movement ends.
        var dynamicBody = dodger.GetComponent<Rigidbody>();
        if (dynamicBody != null)
            Assert.Less(dynamicBody.linearVelocity.magnitude, 0.01f,
                "The jink of " + dodgerClass + " was never taken back off.");
        health.TakeDamage(Hit);
        expected -= Hit;
        AssertHealth(health, expected, "A hit after the i-frames did not land whole.");

        // The cooldown runs from the dodge's start: the gate and the atom are
        // refused out loud, and the refused atom waits for nothing.
        Assert.Less(Time.time - startedAt, Cooldown, "The cooldown elapsed before it was checked.");
        Assert.AreEqual(DodgeResult.CoolingDown, provider.TryDodge());
        LogAssert.Expect(LogType.Warning, RefusalPrefix + DodgeResult.CoolingDown);
        yield return RunRefusedDodgeAtom();
        Assert.IsFalse(provider.IsDodging, "A refused dodge started one.");

        // Once it has elapsed, the atom dodges through the same gate, and its
        // step lasts as long as the dodge: the host despawns only after it.
        while (Time.time < startedAt + Cooldown + Frame)
            yield return null;
        float atomAt = Time.time;
        GameObject feint = SpawnFeint();
        yield return null;
        Assert.IsTrue(feint != null, "The Dodge step ended before its dodge.");
        Assert.IsTrue(provider.IsDodging, "The Dodge atom started no dodge.");
        Assert.IsTrue(provider.IsInvincible, "The Dodge atom started no i-frames.");
        health.TakeDamage(Hit);
        AssertHealth(health, expected, "A hit landed during the atom's i-frames.");
        yield return WaitForDespawn(feint);
        Assert.IsFalse(provider.IsDodging, "The Dodge step ended before its dodge.");
        Assert.GreaterOrEqual(Time.time - atomAt, IFrames - 0.0001f, "The Dodge step ended early.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("DODGE_PROVIDER_VARIANT_PASS dodger=" + dodgerClass
                  + " results=Started,Dodging,CoolingDown moved=" + moved.ToString("F2")
                  + " health=" + health.CurrentHealth + " bystander=" + bystander.CurrentHealth
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudDodgeRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(DodgeProviders.ForPlayer());
        Assert.IsFalse(DodgeProviders.PlayerDodging());
        Assert.AreEqual(DodgeResult.NoProvider, DodgeProviders.DodgePlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedDodgeAtom();

        // A Player that blocks, with a Health: the block provider is not the
        // dodge provider, and GameContext wires no i-frames to its Health.
        string blocker = "Block" + Dodgers[0].Substring("Dodge".Length);
        MonoBehaviour player = SpawnPlayer(blocker);
        GuardHealth health = player.gameObject.AddComponent<GuardHealth>();
        SpawnContext();
        yield return null;
        Assert.IsNull(DodgeProviders.ForPlayer(), blocker + " answered as a dodge provider.");
        Assert.IsNull(health.ReadInvincible, "GameContext wired i-frames to a Player that cannot dodge.");
        Assert.AreEqual(DodgeResult.NoProvider, DodgeProviders.DodgePlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedDodgeAtom();
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth - Hit, "A Player that cannot dodge refused a hit.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("DODGE_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}
