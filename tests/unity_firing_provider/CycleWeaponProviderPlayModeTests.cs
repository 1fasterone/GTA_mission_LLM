using System.Collections;
using System.Collections.Generic;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

/// <summary>R4 (S6) acceptance: the CycleWeapon atom and the weapon-cycle input
/// share one firing-provider gate (IFiringProvider.TryCycleWeapon) in every
/// controller variant that implements the provider. This test is hand-written;
/// every runtime class it drives (one Cycle* shooter with a two-weapon loadout
/// and one Reload* shooter with a one-weapon loadout per firing variant,
/// FiringProvider and the ArsenalBehavior that hosts the lowered CycleWeapon
/// atom) is emitted by tools/generate_firing_provider_acceptance.py from
/// production templates. Each case advances real Play Mode frames and asserts
/// the frame count moved.</summary>
public sealed class CycleWeaponProviderPlayModeTests
{
    private const string RefusalPrefix =
        "[atom.CycleWeapon] the firing provider refused the weapon switch: ";
    private const string NoProviderError =
        "[atom.CycleWeapon] no IFiringProvider on the Player: compose a controller with the shoot ability";

    /// <summary>One two-weapon shooter per variant that implements
    /// IFiringProvider. The Python suite (tests/test_cycle_weapon_provider.py)
    /// pins this list to the acceptance generator's cycle_variants(), so a
    /// variant cannot be added to one and not the other.</summary>
    private static readonly string[] Shooters =
    {
        "CycleFirstPerson", "CycleThirdPerson", "CycleTopDown",
        "Cycle2dPlatformer", "Cycle2dTopdown", "Cycle2dFighting", "CyclePlatformer25d",
        "CycleFlying", "CycleSwimming", "CycleClimbing", "CycleAircraft", "CycleFighting",
    };

    private readonly List<GameObject> _spawned = new List<GameObject>();

    [SetUp]
    public void SetUp()
    {
        // Hit-scan aims along the shooter's own forward without Camera.main.
        foreach (Camera sceneCamera in Object.FindObjectsByType<Camera>(FindObjectsSortMode.None))
            sceneCamera.tag = "Untagged";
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

    private MonoBehaviour SpawnShooter(string shooterClass)
    {
        System.Type type = System.Type.GetType(shooterClass + ", FiringProvider.Runtime");
        Assert.IsNotNull(type, "The acceptance generator emitted no " + shooterClass + ".");
        var player = new GameObject("Player") { tag = "Player" };
        _spawned.Add(player);
        // Awake runs here: loadout, magazine, reserve and the variant's own body.
        var shooter = (MonoBehaviour)player.AddComponent(type);
        // Update reads hardware input, which batchmode cannot drive. The test
        // calls the gates exactly as the Update input and the atoms do.
        shooter.enabled = false;
        return shooter;
    }

    /// <summary>Runs the lowered CycleWeapon atom through its real host: the
    /// generated ArsenalBehavior runs entities[Arsenal].atoms ([CycleWeapon,
    /// Despawn self]) once from Start, as EntitySpawner's AddComponent would,
    /// then despawns that host.</summary>
    private IEnumerator RunCycleAtom()
    {
        var host = new GameObject("Arsenal_0");
        _spawned.Add(host);
        host.AddComponent<ArsenalBehavior>();
        yield return null;
        yield return null;
        Assert.IsTrue(host == null, "ArsenalBehavior did not despawn its own host.");
    }

    [UnityTest]
    public IEnumerator CycleWeaponAtomAndInputShareOneGate(
        [ValueSource(nameof(Shooters))] string shooterClass)
    {
        int startFrame = Time.frameCount;
        MonoBehaviour shooter = SpawnShooter(shooterClass);
        IFiringProvider provider = FiringProviders.ForPlayer();
        Assert.AreSame(shooter, provider, "The Player's provider is not the " + shooterClass + ".");
        yield return null;
        // Sidearm (magazine 3) is selected; Shotgun (magazine 2) is next.
        Assert.AreEqual(0, provider.CurrentWeaponIndex);
        Assert.AreEqual(3, provider.CurrentAmmo);
        Assert.AreEqual(4, provider.ReserveAmmo);

        // The atom selects the next weapon through the one gate. The Shotgun's
        // magazine holds two, so the third round goes back to reserve.
        yield return RunCycleAtom();
        Assert.AreEqual(1, provider.CurrentWeaponIndex,
            "The CycleWeapon atom did not switch weapon in " + shooterClass + ".");
        Assert.AreEqual(2, provider.CurrentAmmo);
        Assert.AreEqual(5, provider.ReserveAmmo);

        // The input's gate wraps forward past the last entry, and back. Two
        // rounds fit the Sidearm, so nothing moves.
        Assert.AreEqual(CycleWeaponResult.Switched, provider.TryCycleWeapon(forward: true));
        Assert.AreEqual(0, provider.CurrentWeaponIndex);
        Assert.AreEqual(CycleWeaponResult.Switched, provider.TryCycleWeapon(forward: false));
        Assert.AreEqual(1, provider.CurrentWeaponIndex);
        Assert.AreEqual(2, provider.CurrentAmmo);
        Assert.AreEqual(5, provider.ReserveAmmo);

        // A reload finishes on the weapon it started on: the gate and the atom
        // both refuse a switch while it runs, and nothing changes.
        Assert.AreEqual(FireResult.Fired, FiringProviders.FirePlayer());
        Assert.AreEqual(ReloadResult.Started, provider.TryReload());
        Assert.AreEqual(CycleWeaponResult.Reloading, FiringProviders.CycleWeaponPlayer());
        LogAssert.Expect(LogType.Warning, RefusalPrefix + CycleWeaponResult.Reloading);
        yield return RunCycleAtom();
        Assert.IsTrue(provider.IsReloading);
        Assert.AreEqual(1, provider.CurrentWeaponIndex);
        yield return new WaitForSeconds(1.3f);
        Assert.IsFalse(provider.IsReloading);
        Assert.AreEqual(2, provider.CurrentAmmo, "The reload did not fill the Shotgun's magazine.");
        Assert.AreEqual(4, provider.ReserveAmmo);

        // A one-weapon loadout (the same variant's reload shooter) has nothing
        // to switch to: the gate and the atom both refuse.
        Object.Destroy(shooter.gameObject);
        yield return null;
        string singleClass = "Reload" + shooterClass.Substring("Cycle".Length);
        MonoBehaviour single = SpawnShooter(singleClass);
        IFiringProvider singleProvider = FiringProviders.ForPlayer();
        Assert.AreSame(single, singleProvider, "The Player's provider is not the " + singleClass + ".");
        yield return null;
        Assert.AreEqual(CycleWeaponResult.SingleWeapon, singleProvider.TryCycleWeapon(forward: true));
        Assert.AreEqual(CycleWeaponResult.SingleWeapon, FiringProviders.CycleWeaponPlayer());
        LogAssert.Expect(LogType.Warning, RefusalPrefix + CycleWeaponResult.SingleWeapon);
        yield return RunCycleAtom();
        Assert.AreEqual(0, singleProvider.CurrentWeaponIndex);
        Assert.AreEqual(2, singleProvider.CurrentAmmo);

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("CYCLE_WEAPON_PROVIDER_VARIANT_PASS shooter=" + shooterClass
                  + " results=Switched,Reloading,SingleWeapon"
                  + " frameAdvance=" + (Time.frameCount - startFrame));
    }

    [UnityTest]
    public IEnumerator NoProviderIsALoudWeaponSwitchRefusal()
    {
        int startFrame = Time.frameCount;
        yield return null;
        Assert.IsNull(FiringProviders.ForPlayer());
        Assert.AreEqual(CycleWeaponResult.NoProvider, FiringProviders.CycleWeaponPlayer());
        LogAssert.Expect(LogType.Error, NoProviderError);
        yield return RunCycleAtom();

        Assert.Greater(Time.frameCount, startFrame, "Play Mode frames did not advance.");
        Debug.Log("CYCLE_WEAPON_PROVIDER_NO_PROVIDER_PASS refused=NoProvider frameAdvance="
                  + (Time.frameCount - startFrame));
    }
}
