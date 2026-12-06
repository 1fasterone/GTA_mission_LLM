using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the SecondaryAttack atom and the kick input
/// share one secondary-attack gate
/// (ISecondaryAttackProvider.TrySecondaryAttack) in every controller variant
/// that implements the provider, the gate owns the cooldown, and a kick
/// strikes the nearest damage receiver in reach ahead of the attacker, as the
/// melee swing and the punch do: a collider with no receiver (the floor, the
/// attacker's own sword) never absorbs it, a receiver behind the attacker is
/// never struck though the overlap reaches it, and the attacker is never
/// struck. On the base templates the kick broke on the first collider and
/// struck behind (21 of 24 red). This test is hand-written; every runtime
/// class it drives (one Kick* kicker per secondary-attack variant, with the
/// secondary_attack ability and no gun, grenades, melee weapon or punch;
/// SecondaryAttackProvider; the MatBehavior that hosts the lowered
/// SecondaryAttack atom; one Punch* puncher and one Melee* attacker for the
/// other-contract refusals) is emitted by
/// tools/generate_firing_provider_acceptance.py from production templates.
/// Each case advances real Play Mode frames and asserts the frame count
/// moved.</summary>
public sealed class SecondaryAttackProviderPlayModeTests
{
    private const string AtomLogPrefix = "[atom.SecondaryAttack]";
    private const string RefusalPrefix =
        "[atom.SecondaryAttack] the secondary attack provider refused the attack: ";
    private const string NoProviderError =
        "[atom.SecondaryAttack] no ISecondaryAttackProvider on the Player: compose a controller with the secondary_attack ability";
    // The ControllerSchema defaults the acceptance kickers keep
    // (secondary_damage, secondary_cooldown; secondary_range is 1.6 m).
    private const float SecondaryDamage = 30f;
    private const float SecondaryCooldown = 0.7f;

    /// <summary>One kick-only kicker per variant that implements
    /// ISecondaryAttackProvider. The Python suite
    /// (tests/test_secondary_attack_provider.py) pins this list to the
    /// acceptance generator's secondary_variants(), so a variant cannot be
    /// added to one and not the other.</summary>
    private static readonly string[] Kickers =
    {
        "KickFirstPerson", "KickThirdPerson", "KickTopDown",
        "Kick2dPlatformer", "Kick2dTopdown", "Kick2dFighting", "KickPlatformer25d",
        "KickFlying", "KickSwimming", "KickClimbing", "KickAircraft", "KickFighting",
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
        // A 2D kicker stands still where the test puts it.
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
        // The kicker queries 2D colliders in a 2D world and 3D ones in 3D.
        if (twoD) solid.AddComponent<BoxCollider2D>().size = new Vector2(size.x, size.y);
        else solid.AddComponent<BoxCollider>().size = size;
        return solid;
    }

    /// <summary>An enemy that takes the kick the way a Health component does.</summary>
    private KickDamageProbe MakeProbe(string name, bool twoD, Vector3 position) =>
        Solid(name, twoD, position, Vector3.one * 0.5f).AddComponent<KickDamageProbe>();

    /// <summary>An enemy whose TakeDamage sits on its root and whose two
    /// colliders sit on children, as a rigged model's often do. The kick must
    /// reach the root, and only once.</summary>
    private KickDamageProbe MakeRig(string name, bool twoD, Vector3 position)
    {
        var root = new GameObject(name);
        _spawned.Add(root);
        root.transform.position = position;
        foreach (float side in new[] { -0.2f, 0.2f })
            Solid(name + "Part", twoD,
                  twoD ? new Vector3(0f, side, 0f) : new Vector3(side, 0f, 0f),
                  Vector3.one * 0.3f, root.transform);
        return root.AddComponent<KickDamageProbe>();
    }

    /// <summary>Runs the lowered SecondaryAttack atom through its real host:
    /// the generated MatBehavior runs entities[Mat].atoms ([SecondaryAttack,
    /// Despawn self]) once from Start, as EntitySpawner's AddComponent would,
    /// then despawns that host.</summary>
    private IEnumerator RunSecondaryAtom()
    {
        var host = new GameObject("Mat_0");
        _spawned.Add(host);
        host.AddComponent<MatBehavior>();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "MatBehavior did not despawn its own host.");
    }

    /// <summary>Waits until the gate's cooldown has run out since a kick at
    /// <paramref name="kickedAt"/> (Time.time).</summary>
    private static IEnumerator WaitOutCooldown(float kickedAt)
    {
        float deadline = Time.realtimeSinceStartup + SecondaryCooldown + 3f;
        while (Time.time < kickedAt + SecondaryCooldown + 0.05f
               && Time.realtimeSinceStartup < deadline)
            yield return null;
        Assert.GreaterOrEqual(Time.time, kickedAt + SecondaryCooldown, "The cooldown never ran out.");
    }

    [UnityTest]
    public IEnumerator SecondaryAttackAtomAndInputShareOneGate(
        [ValueSource(nameof(Kickers))] string kickerClass)
    {
        int startFrame = Time.frameCount;
        bool twoD = kickerClass.StartsWith("Kick2d");
        MonoBehaviour kicker = SpawnPlayer(kickerClass);
        ISecondaryAttackProvider provider = SecondaryAttackProviders.ForPlayer();
        Assert.AreSame(kicker, provider,
            "The Player's secondary-attack provider is not the " + kickerClass + ".");
        // The secondary-attack contract stands alone: a kicker with no gun,
        // grenades, melee weapon or punch is none of the other providers.
        Assert.IsFalse(kicker is IFiringProvider, kickerClass + " implements IFiringProvider.");
        Assert.IsFalse(kicker is IGrenadeProvider, kickerClass + " implements IGrenadeProvider.");
        Assert.IsFalse(kicker is IMeleeProvider, kickerClass + " implements IMeleeProvider.");
        Assert.IsFalse(kicker is IPrimaryAttackProvider,
            kickerClass + " implements IPrimaryAttackProvider.");

        // The kicker's own Health, and its sword: a receiver above a collider
        // in reach. The kick must never strike them. The action probe counts
        // the kick animations the gate plays.
        KickDamageProbe self = kicker.gameObject.AddComponent<KickDamageProbe>();
        KickActionProbe actions = kicker.gameObject.AddComponent<KickActionProbe>();
        Solid("Sword", twoD,
              twoD ? new Vector3(0.4f, 1f, 0f) : new Vector3(0f, 0.5f, 0.4f),
              twoD ? new Vector3(0.6f, 0.1f, 1f) : new Vector3(0.1f, 0.1f, 0.6f),
              kicker.transform);
        // The floor: a collider in reach with no receiver at all.
        Solid("Floor", twoD, new Vector3(0f, -0.05f, 0f), new Vector3(20f, 0.1f, 20f));
        // A 2D kicker faces +x until it moves; a 3D one faces transform.forward.
        Vector3 ahead = twoD ? Vector3.right : Vector3.forward;
        Vector3 chest = Vector3.up * 0.5f;
        KickDamageProbe near = MakeProbe("NearEnemy", twoD, ahead * 1.0f + chest);
        KickDamageProbe rig = MakeRig("RigEnemy", twoD, ahead * 1.5f + chest);
        // Behind the kicker, inside the overlap's reach (it is centered 0.96 m
        // ahead with a 1.6 m radius) and nearer than the enemy ahead: out of
        // the kick all the same. On the base templates it was struck in every
        // variant.
        KickDamageProbe behind = MakeProbe("BehindEnemy", twoD, -ahead * 0.3f + chest);
        yield return null;

        // The atom kicks once through the one gate and strikes the nearest
        // receiver ahead: past the floor and the sword, not the enemy behind,
        // not the rig past the near enemy.
        yield return RunSecondaryAtom();
        float kickedAt = Time.time;
        Assert.AreEqual(0f, behind.received,
            "The kick of " + kickerClass + " struck an enemy within reach behind it.");
        Assert.AreEqual(SecondaryDamage, near.received, 0.001f,
            "The SecondaryAttack atom did not strike the nearest enemy of " + kickerClass + ".");
        Assert.AreEqual(1, near.hits, "One kick struck one enemy more than once.");
        Assert.AreEqual(0f, rig.received, "One kick struck a second, farther enemy.");
        CollectionAssert.AreEqual(new[] { "punch_heavy" }, actions.played,
            "The accepted kick did not play its animation once.");

        // The gate owns the cooldown: the input's call and the atom's resolver
        // are refused, and a refused kick strikes nothing and plays nothing.
        Assert.AreEqual(SecondaryAttackResult.CoolingDown, provider.TrySecondaryAttack());
        Assert.AreEqual(SecondaryAttackResult.CoolingDown,
            SecondaryAttackProviders.SecondaryAttackPlayer());
        Assert.AreEqual(1, near.hits, "A refused kick still struck.");
        Assert.AreEqual(1, actions.played.Count, "A refused kick still played its animation.");

        // After the cooldown the input's gate strikes again, and the atom,
        // asked within the next cooldown, is refused out loud.
        yield return WaitOutCooldown(kickedAt);
        Assert.AreEqual(SecondaryAttackResult.Struck, provider.TrySecondaryAttack());
        kickedAt = Time.time;
        Assert.AreEqual(2, near.hits, "The gate's kick did not strike the nearest enemy.");
        LogAssert.Expect(LogType.Warning, RefusalPrefix + SecondaryAttackResult.CoolingDown);
        yield return RunSecondaryAtom();
        Assert.AreEqual(2, near.hits, "The atom's refused kick still struck.");
        Assert.AreEqual(2, actions.played.Count, "The atom's refused kick played its animation.");

        // With the near enemy gone, the rig is the nearest receiver: its root
        // is struck once, though two of its colliders are in reach.
        Object.Destroy(near.gameObject);
        yield return WaitOutCooldown(kickedAt);
        Assert.AreEqual(SecondaryAttackResult.Struck, provider.TrySecondaryAttack());
        kickedAt = Time.time;
        Assert.AreEqual(SecondaryDamage, rig.received, 0.001f,
            "The kick did not reach the root behind two child colliders in " + kickerClass + ".");
        Assert.AreEqual(1, rig.hits, "The kick struck one body once per collider.");
        float rigDamage = rig.received;

        // Nothing left ahead but the floor and the sword (the enemy behind is
        // still in reach): the gate kicks and misses, still playing the kick,
        // and the atom's miss is not a refusal, so it logs nothing.
        Object.Destroy(rig.gameObject);
        yield return WaitOutCooldown(kickedAt);
        Assert.AreEqual(SecondaryAttackResult.Missed, provider.TrySecondaryAttack());
        kickedAt = Time.time;
        Assert.AreEqual(4, actions.played.Count, "A missed kick played no animation.");
        yield return WaitOutCooldown(kickedAt);
        var atomLogs = new List<string>();
        Application.LogCallback capture = (message, stack, type) =>
        {
            if (message.StartsWith(AtomLogPrefix)) atomLogs.Add(type + ": " + message);
        };
        Application.logMessageReceived += capture;
        try
        {
            yield return RunSecondaryAtom();
        }
        finally
        {
            Application.logMessageReceived -= capture;
        }
        kickedAt = Time.time;
        CollectionAssert.IsEmpty(atomLogs, "The atom reported a miss as a refusal.");
        Assert.AreEqual(5, actions.played.Count, "The atom's missed kick played no animation.");
        Assert.AreEqual(0f, behind.received,
            "The kick of " + kickerClass + " struck an enemy behind it.");
        Assert.AreEqual(0f, self.received, "The kick struck the kicker itself.");

        if (kickerClass == "Kick2dFighting")
        {
            // The fighter kicks the way it faces: turned to -x, the enemy that
            // stood behind it is in front, and one at +x, nearer and in reach,
            // is behind.
            var facing = kicker.GetType().GetField(
                "_facing", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic);
            Assert.IsNotNull(facing, "Kick2dFighting tracks no _facing.");
            facing.SetValue(kicker, -1f);
            KickDamageProbe right = MakeProbe("RightEnemy", true, Vector3.right * 0.3f + chest);
            yield return WaitOutCooldown(kickedAt);
            Assert.AreEqual(SecondaryAttackResult.Struck, provider.TrySecondaryAttack());
            Assert.AreEqual(SecondaryDamage, behind.received, 0.001f,
                "The fighter turned to -x did not strike the enemy now in front of it.");
            Assert.AreEqual(0f, right.received, "The fighter turned to -x struck behind it.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("SECONDARY_ATTACK_PROVIDER_VARIANT_PASS kicker=" + kickerClass
                  + " results=Struck,CoolingDown,Missed damage=" + SecondaryDamage
                  + " rigDamage=" + rigDamage
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudSecondaryAttackRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(SecondaryAttackProviders.ForPlayer());
        Assert.AreEqual(SecondaryAttackResult.NoProvider,
            SecondaryAttackProviders.SecondaryAttackPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunSecondaryAtom();

        // A Player that punches, then one with a melee weapon: neither the
        // primary-attack nor the melee provider, which strike the same way, is
        // the secondary-attack provider.
        string variant = Kickers[0].Substring("Kick".Length);
        foreach (string other in new[] { "Punch" + variant, "Melee" + variant })
        {
            MonoBehaviour player = SpawnPlayer(other);
            yield return null;
            Assert.IsNull(SecondaryAttackProviders.ForPlayer(),
                other + " answered as a secondary-attack provider.");
            Assert.AreEqual(SecondaryAttackResult.NoProvider,
                SecondaryAttackProviders.SecondaryAttackPlayer());
            LogAssert.Expect(LogType.Error, NoProviderError);
            yield return RunSecondaryAtom();
            Object.Destroy(player.gameObject);
            yield return null;
            Assert.IsNull(GameObject.FindWithTag("Player"), other + " survived its case.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("SECONDARY_ATTACK_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}

/// <summary>Counts the TakeDamage messages a kick sends it.</summary>
public sealed class KickDamageProbe : MonoBehaviour
{
    public float received;
    public int hits;

    public void TakeDamage(float amount)
    {
        received += amount;
        hits++;
    }
}

/// <summary>Records the actions the kicker's gate plays (the animation
/// micro's PlayAction message).</summary>
public sealed class KickActionProbe : MonoBehaviour
{
    public readonly List<string> played = new List<string>();

    public void PlayAction(string action) => played.Add(action);
}
