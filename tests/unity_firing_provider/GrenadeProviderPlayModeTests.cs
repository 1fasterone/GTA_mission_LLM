using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the ThrowGrenade atom and the grenade input
/// share one grenade-provider gate (IGrenadeProvider.TryThrowGrenade) in every
/// controller variant that implements the provider, and a throw with no
/// grenadePrefab assigned (the only kind any generator makes) is a real grenade
/// whose fuse damages what stands beside it. This test is hand-written; every
/// runtime class it drives (one Grenade* thrower per grenade variant, with the
/// throw_grenade ability and no gun; GrenadeProvider; GrenadeFuse; the
/// DepotBehavior that hosts the lowered ThrowGrenade atom; one Reload* shooter
/// for the gun-only refusal) is emitted by
/// tools/generate_firing_provider_acceptance.py from production templates. Each
/// case advances real Play Mode frames and asserts the frame count moved.</summary>
public sealed class GrenadeProviderPlayModeTests
{
    private const string RefusalPrefix =
        "[atom.ThrowGrenade] the grenade provider refused the throw: ";
    private const string NoProviderError =
        "[atom.ThrowGrenade] no IGrenadeProvider on the Player: compose a controller with the throw_grenade ability";
    // The Controller.cs.j2 defaults the acceptance throwers keep.
    private const int MaxGrenades = 3;
    private const float FuseTime = 2f;
    private const float GrenadeDamage = 60f;

    /// <summary>One grenade-only thrower per variant that implements
    /// IGrenadeProvider. The Python suite (tests/test_throw_grenade_provider.py)
    /// pins this list to the acceptance generator's grenade_variants(), so a
    /// variant cannot be added to one and not the other.</summary>
    private static readonly string[] Throwers =
    {
        "GrenadeFirstPerson", "GrenadeThirdPerson", "GrenadeTopDown",
        "Grenade2dPlatformer", "Grenade2dTopdown", "Grenade2dFighting", "GrenadePlatformer25d",
        "GrenadeFlying", "GrenadeSwimming", "GrenadeClimbing", "GrenadeAircraft", "GrenadeFighting",
    };

    private readonly List<GameObject> _spawned = new List<GameObject>();

    [SetUp]
    public void SetUp()
    {
        Assert.IsNull(GameObject.FindWithTag("Player"), "A previous Player survived teardown.");
        Assert.AreEqual(0, LiveGrenades().Length, "A previous grenade survived teardown.");
    }

    [UnityTearDown]
    public IEnumerator TearDown()
    {
        foreach (GameObject instance in _spawned)
            if (instance != null) Object.Destroy(instance);
        _spawned.Clear();
        // Grenades the gate threw whose fuse the case did not wait out.
        foreach (GrenadeFuse fuse in LiveGrenades())
            Object.Destroy(fuse.gameObject);
        yield return null;
    }

    private static GrenadeFuse[] LiveGrenades() =>
        Object.FindObjectsByType<GrenadeFuse>(FindObjectsSortMode.None);

    private MonoBehaviour SpawnPlayer(string controllerClass)
    {
        System.Type type = System.Type.GetType(controllerClass + ", FiringProvider.Runtime");
        Assert.IsNotNull(type, "The acceptance generator emitted no " + controllerClass + ".");
        var player = new GameObject("Player") { tag = "Player" };
        _spawned.Add(player);
        // Awake runs here: the grenade count and the variant's own body.
        var controller = (MonoBehaviour)player.AddComponent(type);
        // Update reads hardware input, which batchmode cannot drive. The test
        // calls the gate exactly as the Update input and the atom do.
        controller.enabled = false;
        return controller;
    }

    /// <summary>A trigger that takes the blast the way a Health component
    /// does: GrenadeFuse sends it TakeDamage.</summary>
    private GrenadeDamageProbe MakeProbe(string name, bool twoD, Vector3 position)
    {
        var probe = new GameObject(name);
        _spawned.Add(probe);
        probe.transform.position = position;
        // GrenadeFuse queries 3D and 2D colliders alike; a 2D variant's world
        // is 2D, so its probe is too.
        if (twoD) probe.AddComponent<BoxCollider2D>().isTrigger = true;
        else probe.AddComponent<BoxCollider>().isTrigger = true;
        return probe.AddComponent<GrenadeDamageProbe>();
    }

    /// <summary>A body whose TakeDamage sits on its root and whose two trigger
    /// colliders sit on children, as a rigged model's often do. The blast must
    /// reach the root, and only once.</summary>
    private GrenadeDamageProbe MakeRig(string name, bool twoD, Vector3 position)
    {
        var root = new GameObject(name);
        _spawned.Add(root);
        root.transform.position = position;
        foreach (float side in new[] { -0.2f, 0.2f })
        {
            var part = new GameObject(name + "Part");
            part.transform.SetParent(root.transform, false);
            part.transform.localPosition = new Vector3(side, 0f, 0f);
            if (twoD) part.AddComponent<BoxCollider2D>().isTrigger = true;
            else part.AddComponent<BoxCollider>().isTrigger = true;
        }
        return root.AddComponent<GrenadeDamageProbe>();
    }

    /// <summary>Runs the lowered ThrowGrenade atom through its real host: the
    /// generated DepotBehavior runs entities[Depot].atoms ([ThrowGrenade,
    /// Despawn self]) once from Start, as EntitySpawner's AddComponent would,
    /// then despawns that host.</summary>
    private IEnumerator RunGrenadeAtom()
    {
        var host = new GameObject("Depot_0");
        _spawned.Add(host);
        host.AddComponent<DepotBehavior>();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "DepotBehavior did not despawn its own host.");
    }

    [UnityTest]
    public IEnumerator ThrowGrenadeAtomAndInputShareOneGate(
        [ValueSource(nameof(Throwers))] string throwerClass)
    {
        int startFrame = Time.frameCount;
        bool twoD = throwerClass.StartsWith("Grenade2d");
        MonoBehaviour thrower = SpawnPlayer(throwerClass);
        IGrenadeProvider provider = GrenadeProviders.ForPlayer();
        Assert.AreSame(thrower, provider, "The Player's grenade provider is not the " + throwerClass + ".");
        // The grenade contract stands alone: a thrower with no gun is no firing provider.
        Assert.IsFalse(thrower is IFiringProvider, throwerClass + " implements IFiringProvider.");
        yield return null;
        Assert.AreEqual(MaxGrenades, provider.GrenadesLeft);

        // The atom throws one grenade through the one gate. No prefab is
        // assigned, so it is the generated grenade with its fuse.
        yield return RunGrenadeAtom();
        Assert.AreEqual(MaxGrenades - 1, provider.GrenadesLeft,
            "The ThrowGrenade atom did not spend a grenade in " + throwerClass + ".");
        GrenadeFuse[] live = LiveGrenades();
        Assert.AreEqual(1, live.Length, "The atom's throw built no grenade in " + throwerClass + ".");
        GrenadeFuse fuse = live[0];
        GameObject grenade = fuse.gameObject;
        Assert.AreEqual("Grenade", grenade.name);
        Assert.AreSame(thrower.gameObject, fuse.thrower);
        if (twoD)
        {
            Assert.IsNotNull(grenade.GetComponent<Rigidbody2D>());
            Assert.IsNotNull(grenade.GetComponent<CircleCollider2D>());
            Assert.IsNull(grenade.GetComponent<Collider>(), "A 2D grenade kept its 3D collider.");
        }
        else
        {
            Assert.IsNotNull(grenade.GetComponent<Rigidbody>());
            Assert.IsNotNull(grenade.GetComponent<SphereCollider>());
        }

        // One probe rides beside the grenade, one stands far outside the blast.
        Vector3 thrownFrom = grenade.transform.position;
        GrenadeDamageProbe near = MakeProbe("NearProbe", twoD, thrownFrom + Vector3.up);
        near.follow = grenade.transform;
        near.offset = Vector3.up;
        GrenadeDamageProbe far = MakeProbe("FarProbe", twoD, thrownFrom + new Vector3(500f, 500f, 0f));
        // A third rides below it with its colliders on children and its
        // TakeDamage on the root.
        GrenadeDamageProbe rig = MakeRig("RigProbe", twoD, thrownFrom + Vector3.down);
        rig.follow = grenade.transform;
        rig.offset = Vector3.down;

        Vector3 last = thrownFrom;
        float deadline = Time.realtimeSinceStartup + FuseTime + 3f;
        while (grenade != null && Time.realtimeSinceStartup < deadline)
        {
            last = grenade.transform.position;
            yield return null;
        }
        Assert.IsTrue(grenade == null, "The grenade did not detonate in " + throwerClass + ".");
        Assert.Greater(Vector3.Distance(last, thrownFrom), 1f,
            "The grenade was not launched in " + throwerClass + ".");
        Assert.AreEqual(GrenadeDamage, near.received, 0.001f,
            "The blast did not damage what stood beside it in " + throwerClass + ".");
        Assert.AreEqual(1, near.hits, "The blast struck one object more than once.");
        Assert.AreEqual(0f, far.received, "The blast reached past its radius.");
        Assert.AreEqual(GrenadeDamage, rig.received, 0.001f,
            "The blast did not reach the root behind two child colliders in " + throwerClass + ".");
        Assert.AreEqual(1, rig.hits, "The blast struck one body once per collider.");

        // The input's gate throws the last two, then refuses; so does the atom,
        // and a refused throw builds no grenade.
        Assert.AreEqual(GrenadeResult.Thrown, provider.TryThrowGrenade());
        Assert.AreEqual(GrenadeResult.Thrown, provider.TryThrowGrenade());
        Assert.AreEqual(0, provider.GrenadesLeft);
        Assert.AreEqual(GrenadeResult.NoGrenades, provider.TryThrowGrenade());
        Assert.AreEqual(GrenadeResult.NoGrenades, GrenadeProviders.ThrowPlayer());
        LogAssert.Expect(LogType.Warning, RefusalPrefix + GrenadeResult.NoGrenades);
        yield return RunGrenadeAtom();
        Assert.AreEqual(0, provider.GrenadesLeft);
        Assert.AreEqual(2, LiveGrenades().Length, "A refused throw still built a grenade.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("GRENADE_PROVIDER_VARIANT_PASS thrower=" + throwerClass
                  + " results=Thrown,NoGrenades damage=" + near.received
                  + " rigDamage=" + rig.received
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudGrenadeRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        // No Player at all.
        Assert.IsNull(GrenadeProviders.ForPlayer());
        Assert.AreEqual(GrenadeResult.NoProvider, GrenadeProviders.ThrowPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunGrenadeAtom();

        // A Player with a gun and no grenades: the firing provider is not the
        // grenade provider.
        string gunOnly = "Reload" + Throwers[0].Substring("Grenade".Length);
        MonoBehaviour shooter = SpawnPlayer(gunOnly);
        yield return null;
        Assert.AreSame(shooter, FiringProviders.ForPlayer());
        Assert.IsNull(GrenadeProviders.ForPlayer(), gunOnly + " answered as a grenade provider.");
        Assert.AreEqual(GrenadeResult.NoProvider, GrenadeProviders.ThrowPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunGrenadeAtom();
        Assert.AreEqual(0, LiveGrenades().Length, "A refused throw still built a grenade.");

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("GRENADE_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}

/// <summary>Counts the TakeDamage messages a grenade's blast sends it, and can
/// ride beside a moving grenade at a fixed offset.</summary>
public sealed class GrenadeDamageProbe : MonoBehaviour
{
    public Transform follow;
    public Vector3 offset;
    public float received;
    public int hits;

    private void LateUpdate()
    {
        if (follow != null) transform.position = follow.position + offset;
    }

    public void TakeDamage(float amount)
    {
        received += amount;
        hits++;
    }
}
