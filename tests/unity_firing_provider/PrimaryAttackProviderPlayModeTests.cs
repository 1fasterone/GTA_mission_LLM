using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the PrimaryAttack atom and the punch input
/// share one primary-attack gate (IPrimaryAttackProvider.TryPrimaryAttack) in
/// every controller variant that implements the provider, the gate owns the
/// cooldown, and a punch strikes the nearest damage receiver in reach ahead of
/// the attacker, as the melee swing does: a collider with no receiver (the
/// floor, the attacker's own sword) never absorbs it, a receiver behind the
/// attacker is never struck though the overlap reaches it, and the attacker is
/// never struck. On main's templates the punch broke on the first collider and
/// struck behind (21 of 24 red). This test is hand-written; every runtime
/// class it drives (one Punch* puncher per primary-attack variant, with the
/// primary_attack ability and no gun, grenades or melee weapon;
/// PrimaryAttackProvider; the GymBehavior that hosts the lowered PrimaryAttack
/// atom; one Melee* attacker and one Reload* shooter for the other-contract
/// refusals) is emitted by tools/generate_firing_provider_acceptance.py from
/// production templates. Each case advances real Play Mode frames and asserts
/// the frame count moved.</summary>
public sealed class PrimaryAttackProviderPlayModeTests
{
    private const string AtomLogPrefix = "[atom.PrimaryAttack]";
    private const string RefusalPrefix =
        "[atom.PrimaryAttack] the primary attack provider refused the attack: ";
    private const string NoProviderError =
        "[atom.PrimaryAttack] no IPrimaryAttackProvider on the Player: compose a controller with the primary_attack ability";
    // The ControllerSchema defaults the acceptance punchers keep
    // (primary_damage, primary_cooldown; primary_range is 1.2 m).
    private const float PrimaryDamage = 15f;
    private const float PrimaryCooldown = 0.35f;

    /// <summary>One punch-only puncher per variant that implements
    /// IPrimaryAttackProvider. The Python suite
    /// (tests/test_primary_attack_provider.py) pins this list to the
    /// acceptance generator's primary_variants(), so a variant cannot be added
    /// to one and not the other.</summary>
    private static readonly string[] Punchers =
    {
        "PunchFirstPerson", "PunchThirdPerson", "PunchTopDown",
        "Punch2dPlatformer", "Punch2dTopdown", "Punch2dFighting", "PunchPlatformer25d",
        "PunchFlying", "PunchSwimming", "PunchClimbing", "PunchAircraft", "PunchFighting",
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
        // calls the gate exactly as the Update input and the atom do; the gate
        // keeps its own cooldown, so it runs out with Update disabled.
        controller.enabled = false;
        // A 2D puncher stands still where the test puts it.
        var body2d = player.GetComponent<Rigidbody2D>();
        if (body2d != null) body2d.bodyType = RigidbodyType2D.Kinematic;
        return controller;
    }

    /// <summary>A collider with no TakeDamage anywhere above it, at a world
    /// position, or at a local position under <paramref name="parent"/>.</summary>
    private GameObject Solid(string name, bool twoD, Vector3 position, Vector3 size,
                             Transform parent = null)
    {
        var solid = new GameObject(name);
        if (parent != null)
        {
            solid.transform.SetParent(parent, false);
            solid.transform.localPosition = position;
        }
        else
        {
            _spawned.Add(solid);
            solid.transform.position = position;
        }
        // The puncher queries 2D colliders in a 2D world and 3D ones in 3D.
        if (twoD) solid.AddComponent<BoxCollider2D>().size = new Vector2(size.x, size.y);
        else solid.AddComponent<BoxCollider>().size = size;
        return solid;
    }

    /// <summary>An enemy that takes the punch the way a Health component does.</summary>
    private PunchDamageProbe MakeProbe(string name, bool twoD, Vector3 position) =>
        Solid(name, twoD, position, Vector3.one * 0.5f).AddComponent<PunchDamageProbe>();

    /// <summary>An enemy whose TakeDamage sits on its root and whose two
    /// colliders sit on children, as a rigged model's often do. The punch must
    /// reach the root, and only once.</summary>
    private PunchDamageProbe MakeRig(string name, bool twoD, Vector3 position)
    {
        var root = new GameObject(name);
        _spawned.Add(root);
        root.transform.position = position;
        foreach (float side in new[] { -0.2f, 0.2f })
            Solid(name + "Part", twoD,
                  twoD ? new Vector3(0f, side, 0f) : new Vector3(side, 0f, 0f),
                  Vector3.one * 0.3f, root.transform);
        return root.AddComponent<PunchDamageProbe>();
    }

    /// <summary>Runs the lowered PrimaryAttack atom through its real host: the
    /// generated GymBehavior runs entities[Gym].atoms ([PrimaryAttack, Despawn
    /// self]) once from Start, as EntitySpawner's AddComponent would, then
    /// despawns that host.</summary>
    private IEnumerator RunPrimaryAtom()
    {
        var host = new GameObject("Gym_0");
        _spawned.Add(host);
        host.AddComponent<GymBehavior>();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "GymBehavior did not despawn its own host.");
    }

    /// <summary>Waits until the gate's cooldown has run out since a punch at
    /// <paramref name="punchedAt"/> (Time.time).</summary>
    private static IEnumerator WaitOutCooldown(float punchedAt)
    {
        float deadline = Time.realtimeSinceStartup + PrimaryCooldown + 3f;
        while (Time.time < punchedAt + PrimaryCooldown + 0.05f
               && Time.realtimeSinceStartup < deadline)
            yield return null;
        Assert.GreaterOrEqual(Time.time, punchedAt + PrimaryCooldown, "The cooldown never ran out.");
    }

    [UnityTest]
    public IEnumerator PrimaryAttackAtomAndInputShareOneGate(
        [ValueSource(nameof(Punchers))] string puncherClass)
    {
        int startFrame = Time.frameCount;
        bool twoD = puncherClass.StartsWith("Punch2d");
        MonoBehaviour puncher = SpawnPlayer(puncherClass);
        IPrimaryAttackProvider provider = PrimaryAttackProviders.ForPlayer();
        Assert.AreSame(puncher, provider,
            "The Player's primary-attack provider is not the " + puncherClass + ".");
        // The primary-attack contract stands alone: a puncher with no gun,
        // grenades or melee weapon is none of the other providers.
        Assert.IsFalse(puncher is IFiringProvider, puncherClass + " implements IFiringProvider.");
        Assert.IsFalse(puncher is IGrenadeProvider, puncherClass + " implements IGrenadeProvider.");
        Assert.IsFalse(puncher is IMeleeProvider, puncherClass + " implements IMeleeProvider.");

        // The puncher's own Health, and its sword: a receiver above a collider
        // in reach. The punch must never strike them. The action probe counts
        // the punch animations the gate plays.
        PunchDamageProbe self = puncher.gameObject.AddComponent<PunchDamageProbe>();
        PunchActionProbe actions = puncher.gameObject.AddComponent<PunchActionProbe>();
        Solid("Sword", twoD,
              twoD ? new Vector3(0.4f, 1f, 0f) : new Vector3(0f, 0.5f, 0.4f),
              twoD ? new Vector3(0.6f, 0.1f, 1f) : new Vector3(0.1f, 0.1f, 0.6f),
              puncher.transform);
        // The floor: a collider in reach with no receiver at all.
        Solid("Floor", twoD, new Vector3(0f, -0.05f, 0f), new Vector3(20f, 0.1f, 20f));
        // A 2D puncher faces +x until it moves; a 3D one faces transform.forward.
        Vector3 ahead = twoD ? Vector3.right : Vector3.forward;
        Vector3 chest = Vector3.up * 0.5f;
        PunchDamageProbe near = MakeProbe("NearEnemy", twoD, ahead * 1.0f + chest);
        PunchDamageProbe rig = MakeRig("RigEnemy", twoD, ahead * 1.5f + chest);
        // Behind the puncher, inside the overlap's reach (it is centered 0.72 m
        // ahead with a 1.2 m radius) and nearer than the enemy ahead: out of
        // the punch all the same. On main it was struck in every variant.
        PunchDamageProbe behind = MakeProbe("BehindEnemy", twoD, -ahead * 0.3f + chest);
        yield return null;

        // The atom punches once through the one gate and strikes the nearest
        // receiver ahead: past the floor and the sword, not the enemy behind,
        // not the rig past the near enemy.
        yield return RunPrimaryAtom();
        float punchedAt = Time.time;
        Assert.AreEqual(0f, behind.received,
            "The punch of " + puncherClass + " struck an enemy within reach behind it.");
        Assert.AreEqual(PrimaryDamage, near.received, 0.001f,
            "The PrimaryAttack atom did not strike the nearest enemy of " + puncherClass + ".");
        Assert.AreEqual(1, near.hits, "One punch struck one enemy more than once.");
        Assert.AreEqual(0f, rig.received, "One punch struck a second, farther enemy.");
        CollectionAssert.AreEqual(new[] { "punch_light" }, actions.played,
            "The accepted punch did not play its animation once.");

        // The gate owns the cooldown: the input's call and the atom's resolver
        // are refused, and a refused punch strikes nothing and plays nothing.
        Assert.AreEqual(PrimaryAttackResult.CoolingDown, provider.TryPrimaryAttack());
        Assert.AreEqual(PrimaryAttackResult.CoolingDown, PrimaryAttackProviders.PrimaryAttackPlayer());
        Assert.AreEqual(1, near.hits, "A refused punch still struck.");
        Assert.AreEqual(1, actions.played.Count, "A refused punch still played its animation.");

        // After the cooldown the input's gate strikes again, and the atom,
        // asked within the next cooldown, is refused out loud.
        yield return WaitOutCooldown(punchedAt);
        Assert.AreEqual(PrimaryAttackResult.Struck, provider.TryPrimaryAttack());
        punchedAt = Time.time;
        Assert.AreEqual(2, near.hits, "The gate's punch did not strike the nearest enemy.");
        LogAssert.Expect(LogType.Warning, RefusalPrefix + PrimaryAttackResult.CoolingDown);
        yield return RunPrimaryAtom();
        Assert.AreEqual(2, near.hits, "The atom's refused punch still struck.");
        Assert.AreEqual(2, actions.played.Count, "The atom's refused punch played its animation.");

        // With the near enemy gone, the rig is the nearest receiver: its root
        // is struck once, though two of its colliders are in reach.
        Object.Destroy(near.gameObject);
        yield return WaitOutCooldown(punchedAt);
        Assert.AreEqual(PrimaryAttackResult.Struck, provider.TryPrimaryAttack());
        punchedAt = Time.time;
        Assert.AreEqual(PrimaryDamage, rig.received, 0.001f,
            "The punch did not reach the root behind two child colliders in " + puncherClass + ".");
        Assert.AreEqual(1, rig.hits, "The punch struck one body once per collider.");
        float rigDamage = rig.received;

        // Nothing left ahead but the floor and the sword (the enemy behind is
        // still in reach): the gate punches and misses, still playing the
        // punch, and the atom's miss is not a refusal, so it logs nothing.
        Object.Destroy(rig.gameObject);
        yield return WaitOutCooldown(punchedAt);
        Assert.AreEqual(PrimaryAttackResult.Missed, provider.TryPrimaryAttack());
        punchedAt = Time.time;
        Assert.AreEqual(4, actions.played.Count, "A missed punch played no animation.");
        yield return WaitOutCooldown(punchedAt);
        var atomLogs = new List<string>();
        Application.LogCallback capture = (message, stack, type) =>
        {
            if (message.StartsWith(AtomLogPrefix)) atomLogs.Add(type + ": " + message);
        };
        Application.logMessageReceived += capture;
        try
        {
            yield return RunPrimaryAtom();
        }
        finally
        {
            Application.logMessageReceived -= capture;
        }
        punchedAt = Time.time;
        CollectionAssert.IsEmpty(atomLogs, "The atom reported a miss as a refusal.");
        Assert.AreEqual(5, actions.played.Count, "The atom's missed punch played no animation.");
        Assert.AreEqual(0f, behind.received,
            "The punch of " + puncherClass + " struck an enemy behind it.");
        Assert.AreEqual(0f, self.received, "The punch struck the puncher itself.");

        if (puncherClass == "Punch2dFighting")
        {
            // The fighter punches the way it faces: turned to -x, the enemy
            // that stood behind it is in front, and one at +x, nearer and in
            // reach, is behind.
            var facing = puncher.GetType().GetField(
                "_facing", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic);
            Assert.IsNotNull(facing, "Punch2dFighting tracks no _facing.");
            facing.SetValue(puncher, -1f);
            PunchDamageProbe right = MakeProbe("RightEnemy", true, Vector3.right * 0.3f + chest);
            yield return WaitOutCooldown(punchedAt);
            Assert.AreEqual(PrimaryAttackResult.Struck, provider.TryPrimaryAttack());
            Assert.AreEqual(PrimaryDamage, behind.received, 0.001f,
                "The fighter turned to -x did not strike the enemy now in front of it.");
            Assert.AreEqual(0f, right.received, "The fighter turned to -x struck behind it.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("PRIMARY_ATTACK_PROVIDER_VARIANT_PASS puncher=" + puncherClass
                  + " results=Struck,CoolingDown,Missed damage=" + PrimaryDamage
                  + " rigDamage=" + rigDamage
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudPrimaryAttackRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(PrimaryAttackProviders.ForPlayer());
        Assert.AreEqual(PrimaryAttackResult.NoProvider, PrimaryAttackProviders.PrimaryAttackPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunPrimaryAtom();

        // A Player with a melee weapon, then one with a gun: neither the melee
        // provider, which strikes the same way, nor the firing provider is the
        // primary-attack provider.
        string variant = Punchers[0].Substring("Punch".Length);
        foreach (string other in new[] { "Melee" + variant, "Reload" + variant })
        {
            MonoBehaviour player = SpawnPlayer(other);
            yield return null;
            Assert.IsNull(PrimaryAttackProviders.ForPlayer(),
                other + " answered as a primary-attack provider.");
            Assert.AreEqual(PrimaryAttackResult.NoProvider, PrimaryAttackProviders.PrimaryAttackPlayer());
            LogAssert.Expect(LogType.Error, NoProviderError);
            yield return RunPrimaryAtom();
            Object.Destroy(player.gameObject);
            yield return null;
            Assert.IsNull(GameObject.FindWithTag("Player"), other + " survived its case.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("PRIMARY_ATTACK_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}

/// <summary>Counts the TakeDamage messages a punch sends it.</summary>
public sealed class PunchDamageProbe : MonoBehaviour
{
    public float received;
    public int hits;

    public void TakeDamage(float amount)
    {
        received += amount;
        hits++;
    }
}

/// <summary>Records the actions the puncher's gate plays (the animation
/// micro's PlayAction message).</summary>
public sealed class PunchActionProbe : MonoBehaviour
{
    public readonly List<string> played = new List<string>();

    public void PlayAction(string action) => played.Add(action);
}
