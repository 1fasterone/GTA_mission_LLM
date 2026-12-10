using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the Block atom and the held block input share
/// one guard gate (IBlockProvider.TryBlock) in every controller variant that
/// implements the provider, and the guard reaches damage: the Player's Health
/// absorbs the guard's fraction of each hit through the ReadGuard delegate the
/// generated GameContext points at the block provider on its own object. On
/// the base templates the held key set a flag nothing read, so a block
/// absorbed nothing, and a block-only controller did not compile (CS0103: the
/// block line read dodge's _isDodging). This test is hand-written; every
/// runtime class it drives (one Block* blocker per block variant with the
/// block ability alone; GuardDodger with block and dodge, and the
/// DodgeProvider it dodges through; BlockProvider;
/// GuardHealth and the GameContext whose bridge wires it; the RampartBehavior
/// that hosts the lowered Block atom; one Kick* kicker for the other-contract
/// refusal) is emitted by tools/generate_firing_provider_acceptance.py from
/// production templates. Each case advances real Play Mode frames and asserts
/// the frame count moved.</summary>
public sealed class BlockProviderPlayModeTests
{
    private const string RefusalPrefix = "[atom.Block] the block provider refused the guard: ";
    private const string NoProviderError =
        "[atom.Block] no IBlockProvider on the Player: compose a controller with the block ability";
    // The ControllerSchema default the acceptance blockers keep (block_reduction).
    private const float Guard = 0.7f;
    // The Rampart entity's Block duration (BLOCK_SECONDS in the generator).
    private const float BlockSeconds = 0.5f;
    // GuardHealth: the health schema's 100 HP, no invulnerability window.
    private const float FullHealth = 100f;
    private const float Hit = 10f;
    // The mid-dodge case's fixed frame time: the dodge's 0.15 s window then
    // outlasts the frames the refused atom needs, however long a batchmode
    // frame takes.
    private const float Frame = 0.02f;

    /// <summary>One block-only blocker per variant that implements
    /// IBlockProvider. The Python suite (tests/test_block_provider.py) pins
    /// this list to the acceptance generator's block_variants(), so a variant
    /// cannot be added to one and not the other.</summary>
    private static readonly string[] Blockers =
    {
        "BlockFirstPerson", "BlockThirdPerson", "BlockTopDown",
        "Block2dPlatformer", "Block2dTopdown", "Block2dFighting", "BlockPlatformer25d",
        "BlockFlying", "BlockSwimming", "BlockClimbing", "BlockAircraft", "BlockFighting",
    };

    private readonly List<GameObject> _spawned = new List<GameObject>();

    [SetUp]
    public void SetUp()
    {
        Assert.IsNull(GameObject.FindWithTag("Player"), "A previous Player survived teardown.");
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
        // calls the gate exactly as the held input and the atom do.
        controller.enabled = false;
        var body2d = player.GetComponent<Rigidbody2D>();
        if (body2d != null) body2d.bodyType = RigidbodyType2D.Kinematic;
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

    /// <summary>Spawns the generated RampartBehavior, which runs
    /// entities[Rampart].atoms ([Block 0.5 s, Despawn self]) once from Start,
    /// as EntitySpawner's AddComponent would.</summary>
    private GameObject SpawnRampart()
    {
        var host = new GameObject("Rampart_0");
        _spawned.Add(host);
        host.AddComponent<RampartBehavior>();
        return host;
    }

    /// <summary>A refused Block raises nothing, so its step waits for nothing:
    /// the host despawns at once.</summary>
    private IEnumerator RunRefusedBlockAtom()
    {
        GameObject host = SpawnRampart();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "A refused Block still held its step.");
    }

    private static IEnumerator WaitForDespawn(GameObject host)
    {
        float deadline = Time.realtimeSinceStartup + BlockSeconds + 5f;
        while (host != null && Time.realtimeSinceStartup < deadline)
            yield return null;
        Assert.IsTrue(host == null, "RampartBehavior never despawned its host.");
    }

    private static void AssertHealth(GuardHealth health, float expected, string message)
    {
        Assert.AreEqual(expected, health.CurrentHealth, 0.001f, message);
    }

    [UnityTest]
    public IEnumerator BlockAtomAndInputShareOneGuard(
        [ValueSource(nameof(Blockers))] string blockerClass)
    {
        int startFrame = Time.frameCount;
        MonoBehaviour blocker = SpawnPlayer(blockerClass);
        IBlockProvider provider = BlockProviders.ForPlayer();
        Assert.AreSame(blocker, provider, "The Player's block provider is not the " + blockerClass + ".");
        // The block contract stands alone: a blocker with no attack is none of
        // the other providers.
        Assert.IsFalse(blocker is IFiringProvider, blockerClass + " implements IFiringProvider.");
        Assert.IsFalse(blocker is IGrenadeProvider, blockerClass + " implements IGrenadeProvider.");
        Assert.IsFalse(blocker is IMeleeProvider, blockerClass + " implements IMeleeProvider.");
        Assert.IsFalse(blocker is IPrimaryAttackProvider,
            blockerClass + " implements IPrimaryAttackProvider.");
        Assert.IsFalse(blocker is ISecondaryAttackProvider,
            blockerClass + " implements ISecondaryAttackProvider.");
        Assert.IsFalse(blocker is IDodgeProvider, blockerClass + " implements IDodgeProvider.");

        GuardHealth health = blocker.gameObject.AddComponent<GuardHealth>();
        GuardHealth bystander = SpawnBystander();
        SpawnContext();
        yield return null;
        // GameContext wired the Player's Health to its own block provider, and
        // nothing to an actor with none.
        Assert.IsNotNull(health.ReadGuard, "GameContext did not wire the Player's guard.");
        Assert.IsNull(bystander.ReadGuard, "GameContext wired a guard to an actor with no block provider.");

        // Down, a hit lands whole.
        Assert.AreEqual(0f, provider.GuardFraction, "The guard was up before anything raised it.");
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth - Hit, "An unguarded hit did not land whole.");

        // Raised through the gate the held key calls, the guard absorbs its
        // fraction of the hit, on this actor only.
        Assert.AreEqual(BlockResult.Raised, provider.TryBlock(0f));
        Assert.AreEqual(Guard, provider.GuardFraction, 0.0001f);
        health.TakeDamage(Hit);
        float guarded = FullHealth - Hit - Hit * (1f - Guard);
        AssertHealth(health, guarded, "The raised guard of " + blockerClass + " absorbed nothing.");
        bystander.TakeDamage(Hit);
        AssertHealth(bystander, FullHealth - Hit, "The Player's guard shielded another actor.");

        // A held key raises it every frame; one raise holds it through the
        // next frame and no further.
        yield return null;
        Assert.AreEqual(Guard, provider.GuardFraction, 0.0001f, "The guard dropped before the next frame.");
        yield return null;
        Assert.AreEqual(0f, provider.GuardFraction, "The guard outlived the frame after its last raise.");
        health.TakeDamage(Hit);
        guarded -= Hit;
        AssertHealth(health, guarded, "A hit after the guard dropped did not land whole.");

        // Refusals raise nothing.
        foreach (float invalid in new[] { -1f, float.NaN, float.PositiveInfinity })
            Assert.AreEqual(BlockResult.InvalidDuration, provider.TryBlock(invalid), "seconds=" + invalid);
        Assert.AreEqual(0f, provider.GuardFraction, "A refused raise raised the guard.");

        // The atom raises the guard for its duration, and its step lasts as
        // long: the host despawns only after the guard drops.
        float spawnedAt = Time.time;
        GameObject rampart = SpawnRampart();
        yield return null;
        Assert.IsTrue(rampart != null, "The Block step ended before its guard.");
        Assert.AreEqual(Guard, provider.GuardFraction, 0.0001f, "The Block atom raised no guard.");
        health.TakeDamage(Hit);
        guarded -= Hit * (1f - Guard);
        AssertHealth(health, guarded, "The atom's guard absorbed nothing.");
        yield return WaitForDespawn(rampart);
        Assert.GreaterOrEqual(Time.time - spawnedAt, BlockSeconds, "The Block step ended early.");
        Assert.AreEqual(0f, provider.GuardFraction, "The atom's guard outlived its duration.");
        health.TakeDamage(Hit);
        guarded -= Hit;
        AssertHealth(health, guarded, "A hit after the atom's guard did not land whole.");

        // A raise never shortens one already running: the atom's half second
        // inside a five-second guard leaves the five seconds standing.
        Assert.AreEqual(BlockResult.Raised, provider.TryBlock(5f));
        rampart = SpawnRampart();
        yield return WaitForDespawn(rampart);
        Assert.AreEqual(Guard, provider.GuardFraction, 0.0001f, "A shorter raise cut a longer guard short.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("BLOCK_PROVIDER_VARIANT_PASS blocker=" + blockerClass
                  + " results=Raised,InvalidDuration guard=" + Guard
                  + " health=" + health.CurrentHealth + " bystander=" + bystander.CurrentHealth
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator TheGuardStaysDownMidDodge()
    {
        int startFrame = Time.frameCount;
        Time.captureDeltaTime = Frame;
        MonoBehaviour dodger = SpawnPlayer("GuardDodger");
        IBlockProvider provider = BlockProviders.ForPlayer();
        Assert.AreSame(dodger, provider, "The Player's block provider is not the GuardDodger.");
        IDodgeProvider dodge = DodgeProviders.ForPlayer();
        Assert.AreSame(dodger, dodge, "The Player's dodge provider is not the GuardDodger.");
        GuardHealth health = dodger.gameObject.AddComponent<GuardHealth>();
        SpawnContext();
        yield return null;

        // Raised before a dodge, the guard drops for the dodge, started
        // through the dodge gate the Q key calls. The dodge's i-frames, not
        // the guard, decide a hit now: it is refused whole.
        Assert.AreEqual(BlockResult.Raised, provider.TryBlock(5f));
        Assert.AreEqual(DodgeResult.Started, dodge.TryDodge());
        Assert.AreEqual(0f, provider.GuardFraction, "The guard stayed up mid-dodge.");
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth, "A hit landed mid-dodge.");

        // Asked mid-dodge, the gate and the atom are refused out loud.
        Assert.AreEqual(BlockResult.Dodging, provider.TryBlock(1f));
        LogAssert.Expect(LogType.Warning, RefusalPrefix + BlockResult.Dodging);
        yield return RunRefusedBlockAtom();
        Assert.IsTrue(dodge.IsDodging, "The dodge ended before the refused atom ran.");

        // It is back when the dodge ends.
        float deadline = Time.time + 5f;
        while (dodge.IsDodging && Time.time < deadline)
            yield return null;
        Assert.IsFalse(dodge.IsDodging, "The dodge never ended.");
        Assert.AreEqual(Guard, provider.GuardFraction, 0.0001f, "The guard did not come back after the dodge.");
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth - Hit * (1f - Guard),
            "The guard after the dodge absorbed nothing.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("BLOCK_PROVIDER_DODGING_PASS refused=Dodging frameAdvance="
                  + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudBlockRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(BlockProviders.ForPlayer());
        Assert.AreEqual(BlockResult.NoProvider, BlockProviders.BlockPlayer(1f));
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedBlockAtom();

        // A Player that kicks, with a Health: the secondary-attack provider is
        // not the block provider, and GameContext wires no guard to its Health.
        string kicker = "Kick" + Blockers[0].Substring("Block".Length);
        MonoBehaviour player = SpawnPlayer(kicker);
        GuardHealth health = player.gameObject.AddComponent<GuardHealth>();
        SpawnContext();
        yield return null;
        Assert.IsNull(BlockProviders.ForPlayer(), kicker + " answered as a block provider.");
        Assert.IsNull(health.ReadGuard, "GameContext wired a guard to a Player that cannot block.");
        Assert.AreEqual(BlockResult.NoProvider, BlockProviders.BlockPlayer(1f));
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunRefusedBlockAtom();
        health.TakeDamage(Hit);
        AssertHealth(health, FullHealth - Hit, "A Player that cannot block absorbed a hit.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("BLOCK_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}
