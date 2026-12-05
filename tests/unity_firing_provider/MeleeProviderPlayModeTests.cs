using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the MeleeAttack atom and the melee input share
/// one melee-provider gate (IMeleeProvider.TryMeleeAttack) in every controller
/// variant that implements the provider, the gate owns the cooldown, and a
/// swing strikes the nearest damage receiver in reach ahead of the attacker: a
/// collider with no receiver (the floor, the attacker's own sword) never
/// absorbs it, a receiver behind the attacker is never struck though the
/// overlap reaches it, and the attacker is never struck. This test is hand-written;
/// every runtime class it drives (one Melee* attacker per melee variant, with
/// the melee_attack ability and no gun or grenades; MeleeProvider; the
/// DojoBehavior that hosts the lowered MeleeAttack atom; one Reload* shooter and
/// one Grenade* thrower for the other-contract refusals) is emitted by
/// tools/generate_firing_provider_acceptance.py from production templates. Each
/// case advances real Play Mode frames and asserts the frame count moved.</summary>
public sealed class MeleeProviderPlayModeTests
{
    private const string AtomLogPrefix = "[atom.MeleeAttack]";
    private const string RefusalPrefix =
        "[atom.MeleeAttack] the melee provider refused the attack: ";
    private const string NoProviderError =
        "[atom.MeleeAttack] no IMeleeProvider on the Player: compose a controller with the melee_attack ability";
    // The Controller.cs.j2 defaults the acceptance attackers keep.
    private const float MeleeDamage = 25f;
    private const float MeleeCooldown = 0.8f;

    /// <summary>One melee-only attacker per variant that implements
    /// IMeleeProvider. The Python suite (tests/test_melee_provider.py) pins this
    /// list to the acceptance generator's melee_variants(), so a variant cannot
    /// be added to one and not the other.</summary>
    private static readonly string[] Attackers =
    {
        "MeleeFirstPerson", "MeleeThirdPerson", "MeleeTopDown",
        "Melee2dPlatformer", "Melee2dTopdown", "Melee2dFighting", "MeleePlatformer25d",
        "MeleeFlying", "MeleeSwimming", "MeleeClimbing", "MeleeAircraft", "MeleeFighting",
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
        // A 2D attacker stands still where the test puts it.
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
        // The attacker queries 2D colliders in a 2D world and 3D ones in 3D.
        if (twoD) solid.AddComponent<BoxCollider2D>().size = new Vector2(size.x, size.y);
        else solid.AddComponent<BoxCollider>().size = size;
        return solid;
    }

    /// <summary>An enemy that takes the swing the way a Health component does.</summary>
    private MeleeDamageProbe MakeProbe(string name, bool twoD, Vector3 position) =>
        Solid(name, twoD, position, Vector3.one * 0.5f).AddComponent<MeleeDamageProbe>();

    /// <summary>An enemy whose TakeDamage sits on its root and whose two
    /// colliders sit on children, as a rigged model's often do. The swing must
    /// reach the root, and only once.</summary>
    private MeleeDamageProbe MakeRig(string name, bool twoD, Vector3 position)
    {
        var root = new GameObject(name);
        _spawned.Add(root);
        root.transform.position = position;
        foreach (float side in new[] { -0.2f, 0.2f })
            Solid(name + "Part", twoD,
                  twoD ? new Vector3(0f, side, 0f) : new Vector3(side, 0f, 0f),
                  Vector3.one * 0.3f, root.transform);
        return root.AddComponent<MeleeDamageProbe>();
    }

    /// <summary>Runs the lowered MeleeAttack atom through its real host: the
    /// generated DojoBehavior runs entities[Dojo].atoms ([MeleeAttack, Despawn
    /// self]) once from Start, as EntitySpawner's AddComponent would, then
    /// despawns that host.</summary>
    private IEnumerator RunMeleeAtom()
    {
        var host = new GameObject("Dojo_0");
        _spawned.Add(host);
        host.AddComponent<DojoBehavior>();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "DojoBehavior did not despawn its own host.");
    }

    /// <summary>Waits until the gate's cooldown has run out since a swing at
    /// <paramref name="swungAt"/> (Time.time).</summary>
    private static IEnumerator WaitOutCooldown(float swungAt)
    {
        float deadline = Time.realtimeSinceStartup + MeleeCooldown + 3f;
        while (Time.time < swungAt + MeleeCooldown + 0.05f
               && Time.realtimeSinceStartup < deadline)
            yield return null;
        Assert.GreaterOrEqual(Time.time, swungAt + MeleeCooldown, "The cooldown never ran out.");
    }

    [UnityTest]
    public IEnumerator MeleeAttackAtomAndInputShareOneGate(
        [ValueSource(nameof(Attackers))] string attackerClass)
    {
        int startFrame = Time.frameCount;
        bool twoD = attackerClass.StartsWith("Melee2d");
        MonoBehaviour attacker = SpawnPlayer(attackerClass);
        IMeleeProvider provider = MeleeProviders.ForPlayer();
        Assert.AreSame(attacker, provider, "The Player's melee provider is not the " + attackerClass + ".");
        // The melee contract stands alone: an attacker with no gun or grenades
        // is neither of the other providers.
        Assert.IsFalse(attacker is IFiringProvider, attackerClass + " implements IFiringProvider.");
        Assert.IsFalse(attacker is IGrenadeProvider, attackerClass + " implements IGrenadeProvider.");

        // The attacker's own Health, and its sword: a receiver above a collider
        // in reach. The swing must never strike them.
        MeleeDamageProbe self = attacker.gameObject.AddComponent<MeleeDamageProbe>();
        Solid("Sword", twoD,
              twoD ? new Vector3(0.4f, 1f, 0f) : new Vector3(0f, 0.5f, 0.4f),
              twoD ? new Vector3(0.6f, 0.1f, 1f) : new Vector3(0.1f, 0.1f, 0.6f),
              attacker.transform);
        // The floor: a collider in reach with no receiver at all.
        Solid("Floor", twoD, new Vector3(0f, -0.05f, 0f), new Vector3(20f, 0.1f, 20f));
        // A 2D attacker faces +x until it moves; a 3D one faces transform.forward.
        Vector3 ahead = twoD ? Vector3.right : Vector3.forward;
        Vector3 chest = Vector3.up * 0.5f;
        MeleeDamageProbe near = MakeProbe("NearEnemy", twoD, ahead * 1.0f + chest);
        MeleeDamageProbe rig = MakeRig("RigEnemy", twoD, ahead * 1.8f + chest);
        // Behind the attacker, inside the overlap's reach and nearer than the
        // enemy ahead: out of the swing all the same.
        MeleeDamageProbe behind = MakeProbe("BehindEnemy", twoD, -ahead * 0.5f + chest);
        yield return null;

        // The atom swings once through the one gate and strikes the nearest
        // receiver ahead: past the floor and the sword, not the enemy behind,
        // not the rig past the near enemy.
        yield return RunMeleeAtom();
        float swungAt = Time.time;
        Assert.AreEqual(0f, behind.received,
            "The swing of " + attackerClass + " struck an enemy within reach behind it.");
        Assert.AreEqual(MeleeDamage, near.received, 0.001f,
            "The MeleeAttack atom did not strike the nearest enemy of " + attackerClass + ".");
        Assert.AreEqual(1, near.hits, "One swing struck one enemy more than once.");
        Assert.AreEqual(0f, rig.received, "One swing struck a second, farther enemy.");

        // The gate owns the cooldown: the input's call and the atom's resolver
        // are refused, and a refused swing strikes nothing.
        Assert.AreEqual(MeleeResult.CoolingDown, provider.TryMeleeAttack());
        Assert.AreEqual(MeleeResult.CoolingDown, MeleeProviders.MeleePlayer());
        Assert.AreEqual(1, near.hits, "A refused swing still struck.");

        // After the cooldown the input's gate strikes again, and the atom,
        // asked within the next cooldown, is refused out loud.
        yield return WaitOutCooldown(swungAt);
        Assert.AreEqual(MeleeResult.Struck, provider.TryMeleeAttack());
        swungAt = Time.time;
        Assert.AreEqual(2, near.hits, "The gate's swing did not strike the nearest enemy.");
        LogAssert.Expect(LogType.Warning, RefusalPrefix + MeleeResult.CoolingDown);
        yield return RunMeleeAtom();
        Assert.AreEqual(2, near.hits, "The atom's refused swing still struck.");

        // With the near enemy gone, the rig is the nearest receiver: its root
        // is struck once, though two of its colliders are in reach.
        Object.Destroy(near.gameObject);
        yield return WaitOutCooldown(swungAt);
        Assert.AreEqual(MeleeResult.Struck, provider.TryMeleeAttack());
        swungAt = Time.time;
        Assert.AreEqual(MeleeDamage, rig.received, 0.001f,
            "The swing did not reach the root behind two child colliders in " + attackerClass + ".");
        Assert.AreEqual(1, rig.hits, "The swing struck one body once per collider.");
        float rigDamage = rig.received;

        // Nothing left ahead but the floor and the sword (the enemy behind is
        // still in reach): the gate swings and misses, and the atom's miss is
        // not a refusal, so it logs nothing.
        Object.Destroy(rig.gameObject);
        yield return WaitOutCooldown(swungAt);
        Assert.AreEqual(MeleeResult.Missed, provider.TryMeleeAttack());
        swungAt = Time.time;
        yield return WaitOutCooldown(swungAt);
        var atomLogs = new List<string>();
        Application.LogCallback capture = (message, stack, type) =>
        {
            if (message.StartsWith(AtomLogPrefix)) atomLogs.Add(type + ": " + message);
        };
        Application.logMessageReceived += capture;
        try
        {
            yield return RunMeleeAtom();
        }
        finally
        {
            Application.logMessageReceived -= capture;
        }
        swungAt = Time.time;
        CollectionAssert.IsEmpty(atomLogs, "The atom reported a miss as a refusal.");
        Assert.AreEqual(0f, behind.received,
            "The swing of " + attackerClass + " struck an enemy behind it.");
        Assert.AreEqual(0f, self.received, "The swing struck the attacker itself.");

        if (attackerClass == "Melee2dFighting")
        {
            // The fighter swings the way it faces: turned to -x, the enemy that
            // stood behind it is in front, and one at +x, nearer and in reach,
            // is behind.
            var facing = attacker.GetType().GetField(
                "_facing", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic);
            Assert.IsNotNull(facing, "Melee2dFighting tracks no _facing.");
            facing.SetValue(attacker, -1f);
            MeleeDamageProbe right = MakeProbe("RightEnemy", true, Vector3.right * 0.4f + chest);
            yield return WaitOutCooldown(swungAt);
            Assert.AreEqual(MeleeResult.Struck, provider.TryMeleeAttack());
            Assert.AreEqual(MeleeDamage, behind.received, 0.001f,
                "The fighter turned to -x did not strike the enemy now in front of it.");
            Assert.AreEqual(0f, right.received, "The fighter turned to -x struck behind it.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("MELEE_PROVIDER_VARIANT_PASS attacker=" + attackerClass
                  + " results=Struck,CoolingDown,Missed damage=" + MeleeDamage
                  + " rigDamage=" + rigDamage
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudMeleeRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(MeleeProviders.ForPlayer());
        Assert.AreEqual(MeleeResult.NoProvider, MeleeProviders.MeleePlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunMeleeAtom();

        // A Player with a gun, then one with grenades: neither the firing
        // provider nor the grenade provider is the melee provider.
        string variant = Attackers[0].Substring("Melee".Length);
        foreach (string other in new[] { "Reload" + variant, "Grenade" + variant })
        {
            MonoBehaviour player = SpawnPlayer(other);
            yield return null;
            Assert.IsNull(MeleeProviders.ForPlayer(), other + " answered as a melee provider.");
            Assert.AreEqual(MeleeResult.NoProvider, MeleeProviders.MeleePlayer());
            LogAssert.Expect(LogType.Error, NoProviderError);
            yield return RunMeleeAtom();
            Object.Destroy(player.gameObject);
            yield return null;
            Assert.IsNull(GameObject.FindWithTag("Player"), other + " survived its case.");
        }

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("MELEE_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}

/// <summary>Counts the TakeDamage messages a swing sends it.</summary>
public sealed class MeleeDamageProbe : MonoBehaviour
{
    public float received;
    public int hits;

    public void TakeDamage(float amount)
    {
        received += amount;
        hits++;
    }
}
