// Scripted Play Mode playtest (M0 of docs/PLAYABLE_RESET_PLAN.md).
//
// Dropped beside PlayModeSmoke.cs (same asmdef) by src/unity_playtest.py when
// the playtest harness is enabled, and cleaned up afterward. NOT part of normal
// generated output.
//
// The smoke test asks "does it boot". This one asks "can a bot play it": it
// loads the main scene, drives the player with real Input System keyboard
// events for a fixed span, takes screenshots at t=0, t=10 s and the end, and
// writes playtest_report.json into the project root. The report grades eight
// criteria, each "pass", "fail" or "unmeasurable". A criterion this harness
// could not observe is NEVER reported as a pass.
//
//   1 player_visible        player inside the camera frustum at t=0
//   2 input_moves_camera    scripted input moves the player; camera follows
//   3 entities_present      brief-named entities spawned (playtest_expectations.json)
//   4 objective_shown       an Objectives component exists and its text is on screen
//   5 win_reached           Objectives.OnMissionComplete fired during scripted play
//   6 lose_triggers         Health.OnDeath fires (forced damage; see detail)
//   7 layout_structured     spawned entities are spread out, not piled at the origin
//   8 no_console_errors     zero error/exception/assert logs for the whole run
//
// Like PlayModeSmoke this assembly has NO reference to Assembly-CSharp or the
// Input System package: every game type (Objectives, Health) and the whole
// Input System is reached by reflection, so a project missing either cannot
// break compilation of this assembly.
//
// Measured traps (memory: unity-batchmode-playmode-physics):
//   - Batchmode frames last ~30 microseconds. All waits here are on
//     WaitForFixedUpdate / real time, never frame counts. The "10 s" mark is
//     wall-clock seconds since scripted play began; both wall and game time
//     are written to the report.
//   - A trigger fires only after a physics step, so input is applied from the
//     fixed-update loop and each held direction spans many fixed steps.
//   - CharacterController.Move per frame is dropped under minMoveDistance, so
//     the bot never relies on per-frame nudges: keys stay held for >= 1 s.
//   - The scene camera's targetTexture is never reassigned (native assert);
//     screenshots use an isolated copy camera, as in PlayModeSmoke.

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.TestTools;

public class PlayModePlaytest
{
    public const string ReportFilename = "playtest_report.json";
    public const string ShotT0Filename = "playtest_shot_t0.png";
    public const string ShotT10Filename = "playtest_shot_t10.png";
    public const string ShotEndFilename = "playtest_shot_end.png";

    private const float DefaultPlaySeconds = 60f;
    private const float MidShotSeconds = 10f;
    private const float MoveProbeSeconds = 3f;
    private const float MinPlayerTravel = 0.5f;
    private const int SettleFixedSteps = 10;

    private static readonly string ProjectRoot =
        Directory.GetParent(Application.dataPath).FullName;

    // ── Report model (JsonUtility-serializable) ──────────────────────────

    [Serializable]
    private class Criterion
    {
        public int id;
        public string name;
        public string verdict;   // pass | fail | unmeasurable
        public string detail;
    }

    [Serializable]
    private class Report
    {
        public int schema_version = 1;
        public string time_basis = "wall_clock_realtimeSinceStartup";
        public float planned_seconds;
        public float wall_seconds;
        public float game_seconds;
        public bool harness_ok;
        public string harness_note = "";
        public List<Criterion> criteria = new List<Criterion>();
        public List<string> console_errors = new List<string>();
        public List<string> notes = new List<string>();
        public List<string> screenshots = new List<string>();
        public float player_travel;
        public float camera_travel;
        public bool win_reached;
        public float win_at_wall_seconds = -1f;
        public bool death_event_fired;
        public int entity_instances;
        public int entity_instances_near_origin;
    }

    [Serializable]
    private class EntityExpectationDto
    {
        public string name;
        public int expected_count;
        public bool exact = true;
    }

    [Serializable]
    private class ExpectationsDto
    {
        public string locomotion = "walk";
        public bool check_player_tag = true;
        public EntityExpectationDto[] entities;
    }

    private readonly Report _report = new Report();
    private readonly List<string> _logs = new List<string>();

    private void OnLog(string message, string stack, LogType type)
    {
        if (type == LogType.Error || type == LogType.Exception || type == LogType.Assert)
            _logs.Add(type + ": " + message);
    }

    private void Grade(int id, string name, string verdict, string detail)
    {
        _report.criteria.Add(new Criterion { id = id, name = name, verdict = verdict, detail = detail });
    }

    // ── The test ─────────────────────────────────────────────────────────

    [UnityTest]
    [Timeout(900000)]
    public IEnumerator ScriptedPlaytest()
    {
        float planned = DefaultPlaySeconds;
        string envSeconds = Environment.GetEnvironmentVariable("PLAYTEST_SECONDS");
        if (!string.IsNullOrEmpty(envSeconds) &&
            float.TryParse(envSeconds, System.Globalization.NumberStyles.Float,
                           System.Globalization.CultureInfo.InvariantCulture, out float parsed) && parsed > 5f)
        {
            planned = parsed;
            _report.notes.Add("PLAYTEST_SECONDS override: " + planned);
        }
        _report.planned_seconds = planned;

        // The test runner fails a test the instant an error is logged, which
        // would abort the run before any report exists. This harness records
        // every error itself (OnLog -> criterion 8), so tell the runner not to
        // fail on them; the previous value is restored at the end.
        bool prevIgnore = LogAssert.ignoreFailingMessages;
        LogAssert.ignoreFailingMessages = true;
        Application.logMessageReceived += OnLog;
        bool completed = false;
        IEnumerator body = RunPlaytest(planned);
        while (true)
        {
            bool more;
            try { more = body.MoveNext(); }
            catch (Exception ex)
            {
                _report.harness_note = "harness exception: " + ex;
                break;
            }
            if (!more) { completed = true; break; }
            yield return body.Current;
        }
        Application.logMessageReceived -= OnLog;
        LogAssert.ignoreFailingMessages = prevIgnore;

        _report.harness_ok = completed;
        if (!completed)
        {
            // Whatever was not graded is unmeasurable, never a silent pass.
            for (int id = 1; id <= 8; id++)
                if (!_report.criteria.Any(c => c.id == id))
                    Grade(id, CriterionName(id), "unmeasurable", "harness aborted: " + _report.harness_note);
        }
        _report.console_errors.AddRange(_logs);
        _report.criteria.Sort((a, b) => a.id.CompareTo(b.id));
        File.WriteAllText(Path.Combine(ProjectRoot, ReportFilename),
                          JsonUtility.ToJson(_report, true));

        Assert.IsTrue(completed, "playtest harness aborted: " + _report.harness_note);
    }

    private static string CriterionName(int id)
    {
        switch (id)
        {
            case 1: return "player_visible";
            case 2: return "input_moves_camera";
            case 3: return "entities_present";
            case 4: return "objective_shown";
            case 5: return "win_reached";
            case 6: return "lose_triggers";
            case 7: return "layout_structured";
            default: return "no_console_errors";
        }
    }

    private IEnumerator RunPlaytest(float planned)
    {
        SceneManager.LoadScene(0, LoadSceneMode.Single);
        yield return null;
        for (int i = 0; i < SettleFixedSteps; i++)
            yield return new WaitForFixedUpdate();

        var input = new InputDriver(_report.notes);
        GameObject player = FindPlayer();
        Camera cam = FindCamera();
        var startTime = Time.time;
        float wallStart = Time.realtimeSinceStartup;

        // 1. Visible at t=0, with a screenshot.
        yield return CaptureShot(ShotT0Filename);
        GradePlayerVisible(player, cam);

        // Hook WIN before any input is sent.
        object objectives = FindComponentWithEvent("OnMissionComplete");
        bool won = false;
        float wonAt = -1f;
        if (objectives != null)
        {
            try
            {
                var ev = objectives.GetType().GetEvent("OnMissionComplete");
                if (ev != null)
                {
                    Action handler = () => { won = true; wonAt = Time.realtimeSinceStartup - wallStart; };
                    ev.AddEventHandler(objectives, handler);
                }
            }
            catch (Exception ex) { _report.notes.Add("could not hook OnMissionComplete: " + ex.Message); }
        }

        // 2. Probe: hold each move direction until the player actually moves.
        Vector3 p0 = player != null ? player.transform.position : Vector3.zero;
        Vector3 c0 = cam != null ? cam.transform.position : Vector3.zero;
        string[] probeKeys = { "W", "UpArrow", "D", "S", "A" };
        float travel = 0f;
        string movedWith = "";
        if (player != null && input.Available)
        {
            foreach (string key in probeKeys)
            {
                input.SetKeys(key);
                float t0 = Time.realtimeSinceStartup;
                while (Time.realtimeSinceStartup - t0 < MoveProbeSeconds)
                {
                    yield return new WaitForFixedUpdate();
                    if (player == null) break;
                    if (Vector3.Distance(player.transform.position, p0) >= MinPlayerTravel) break;
                }
                input.Release();
                if (player == null) break;
                travel = Vector3.Distance(player.transform.position, p0);
                if (travel >= MinPlayerTravel) { movedWith = key; break; }
            }
        }
        if (player != null) _report.player_travel = Vector3.Distance(player.transform.position, p0);
        if (cam != null) _report.camera_travel = Vector3.Distance(cam.transform.position, c0);
        GradeInputAndCamera(player, cam, input, movedWith);

        // 3-4, 7 do not depend on play length.
        GradeEntities();
        GradeObjective(objectives);
        GradeLayout();

        // 5. Scripted play for the rest of the span.
        string[] pattern = { "W", "W+D", "D", "S+D", "S", "S+A", "A", "W+A" };
        string[] actions = { "Space", "E", "Enter" };
        int step = 0;
        bool midShot = false;
        float nextTurn = 0f, nextAction = 0f;
        while (true)
        {
            float elapsed = Time.realtimeSinceStartup - wallStart;
            input.ClearTap();
            if (elapsed >= planned || won) break;
            if (!midShot && elapsed >= MidShotSeconds)
            {
                midShot = true;
                yield return CaptureShot(ShotT10Filename);
            }
            if (input.Available)
            {
                if (elapsed >= nextTurn)
                {
                    // Prefer the key that worked in the probe; sweep around it.
                    string dir = pattern[step++ % pattern.Length];
                    input.SetKeys(dir);
                    nextTurn = elapsed + 1.5f;
                }
                if (elapsed >= nextAction)
                {
                    input.Tap(actions[(step + (int)elapsed) % actions.Length]);
                    input.TapMouse();
                    nextAction = elapsed + 0.5f;
                }
            }
            yield return new WaitForFixedUpdate();
        }
        input.Release();
        if (!midShot) yield return CaptureShot(ShotT10Filename);   // a short run still gets all three shots
        yield return CaptureShot(ShotEndFilename);

        _report.win_reached = won;
        _report.win_at_wall_seconds = wonAt;
        if (objectives == null)
            Grade(5, "win_reached", "unmeasurable", "no Objectives component in the scene");
        else if (!input.Available)
            Grade(5, "win_reached", "unmeasurable", "Input System not available; bot could not play");
        else if (won || ReadBool(objectives, "MissionComplete"))
            Grade(5, "win_reached", "pass", "OnMissionComplete fired at " + wonAt.ToString("F1") + " s wall");
        else
            Grade(5, "win_reached", "fail", "mission not complete after " +
                  (Time.realtimeSinceStartup - wallStart).ToString("F1") + " s of scripted play" +
                  " (the bot sweeps directions and taps actions; it does not path-find, so this is a lower bound)");

        // 6. Lose trigger (forced).
        yield return CheckLose(player);

        _report.wall_seconds = Time.realtimeSinceStartup - wallStart;
        _report.game_seconds = Time.time - startTime;

        // 8. Console errors — graded last so every phase above is covered.
        if (_logs.Count == 0)
            Grade(8, "no_console_errors", "pass", "0 errors in " + _report.wall_seconds.ToString("F1") + " s");
        else
            Grade(8, "no_console_errors", "fail", _logs.Count + " error(s); first: " + _logs[0]);
    }

    // ── Criteria ─────────────────────────────────────────────────────────

    private void GradePlayerVisible(GameObject player, Camera cam)
    {
        if (player == null) { Grade(1, "player_visible", "fail", "no object tagged Player in the scene"); return; }
        if (cam == null)   { Grade(1, "player_visible", "fail", "no active camera in the scene"); return; }
        Bounds b;
        if (!TryBounds(player, out b)) { b = new Bounds(player.transform.position, Vector3.one); }
        // Visible = any corner or the center of the bounds is inside the frustum,
        // in front of the camera, and the camera is not absurdly far away.
        Vector3[] pts = new Vector3[9];
        pts[0] = b.center;
        int n = 1;
        for (int x = -1; x <= 1; x += 2)
            for (int y = -1; y <= 1; y += 2)
                for (int z = -1; z <= 1; z += 2)
                    pts[n++] = b.center + Vector3.Scale(b.extents, new Vector3(x, y, z));
        int inside = 0;
        foreach (var p in pts)
        {
            Vector3 v = cam.WorldToViewportPoint(p);
            if (v.z > 0f && v.x >= 0f && v.x <= 1f && v.y >= 0f && v.y <= 1f) inside++;
        }
        float dist = Vector3.Distance(cam.transform.position, b.center);
        float size = Mathf.Max(b.size.x, Mathf.Max(b.size.y, b.size.z), 0.01f);
        float apparent = size / Mathf.Max(dist, 0.01f);
        if (inside == 0)
            Grade(1, "player_visible", "fail", "player is outside the camera view at t=0");
        else if (apparent < 0.01f)
            Grade(1, "player_visible", "fail", "player is in view but tiny (size " + size.ToString("F2") +
                  " at distance " + dist.ToString("F1") + ")");
        else
            Grade(1, "player_visible", "pass", inside + "/9 bound points in frame, distance " + dist.ToString("F1"));
    }

    private void GradeInputAndCamera(GameObject player, Camera cam, InputDriver input, string movedWith)
    {
        if (player == null) { Grade(2, "input_moves_camera", "fail", "no player to move"); return; }
        if (!input.Available)
        {
            Grade(2, "input_moves_camera", "unmeasurable", "Input System not available: " + input.WhyNot);
            return;
        }
        if (string.IsNullOrEmpty(movedWith))
        {
            Grade(2, "input_moves_camera", "fail", "no probe key (W, Up, D, S, A) moved the player " +
                  MinPlayerTravel + " m in " + MoveProbeSeconds + " s each");
            return;
        }
        if (cam == null) { Grade(2, "input_moves_camera", "fail", "player moved but no camera"); return; }
        // Camera "follows" if it moved, OR it stayed framing the player (a fixed
        // wide camera is legitimate as long as the player is still in view).
        Vector3 v = cam.WorldToViewportPoint(player.transform.position);
        bool stillInView = v.z > 0f && v.x >= 0f && v.x <= 1f && v.y >= 0f && v.y <= 1f;
        if (_report.camera_travel > 0.05f && stillInView)
            Grade(2, "input_moves_camera", "pass", "moved " + _report.player_travel.ToString("F1") + " m with " +
                  movedWith + "; camera moved " + _report.camera_travel.ToString("F1") + " m, player in view");
        else if (stillInView)
            Grade(2, "input_moves_camera", "pass", "moved " + _report.player_travel.ToString("F1") + " m with " +
                  movedWith + "; fixed camera still frames the player");
        else
            Grade(2, "input_moves_camera", "fail", "player moved " + _report.player_travel.ToString("F1") +
                  " m but left the camera view (camera moved " + _report.camera_travel.ToString("F1") + " m)");
    }

    private void GradeEntities()
    {
        ExpectationsDto exp = null;
        try
        {
            string path = Path.Combine(ProjectRoot, "playtest_expectations.json");
            if (File.Exists(path)) exp = JsonUtility.FromJson<ExpectationsDto>(File.ReadAllText(path));
        }
        catch (Exception) { }
        if (exp == null || exp.entities == null)
        {
            Grade(3, "entities_present", "unmeasurable", "playtest_expectations.json missing or unreadable");
            return;
        }
        var all = AllTransforms();
        var problems = new List<string>();
        int checkedGroups = 0;
        foreach (var e in exp.entities)
        {
            checkedGroups++;
            string prefix = e.name + "_";
            int actual = all.Count(t => t.name.StartsWith(prefix, StringComparison.Ordinal));
            bool ok = e.exact ? actual == e.expected_count : actual >= e.expected_count;
            if (!ok) problems.Add(e.name + " expected " + (e.exact ? "" : ">=") + e.expected_count + " found " + actual);
        }
        if (checkedGroups == 0)
            Grade(3, "entities_present", "unmeasurable", "the schema declares no spawned entity groups");
        else if (problems.Count == 0)
            Grade(3, "entities_present", "pass", checkedGroups + " group(s) match the schema");
        else
            Grade(3, "entities_present", "fail", problems.Count + "/" + checkedGroups + " group(s) wrong: " +
                  string.Join("; ", problems.Take(6)));
    }

    private void GradeObjective(object objectives)
    {
        if (objectives == null)
        {
            Grade(4, "objective_shown", "fail", "no Objectives component in the scene");
            return;
        }
        // Collect the strings an objective could appear as, then look for any
        // of them in a populated on-screen text component (TMP or UGUI).
        var needles = new List<string>();
        try
        {
            string title = ReadString(objectives, "Title");
            if (!string.IsNullOrWhiteSpace(title)) needles.Add(title);
            var list = objectives.GetType().GetProperty("Objectives")?.GetValue(objectives) as IEnumerable;
            if (list != null)
                foreach (object o in list)
                {
                    string d = o.GetType().GetField("description")?.GetValue(o) as string;
                    if (!string.IsNullOrWhiteSpace(d)) needles.Add(d);
                }
        }
        catch (Exception ex) { _report.notes.Add("objective read failed: " + ex.Message); }
        if (needles.Count == 0)
        {
            Grade(4, "objective_shown", "fail", "Objectives component holds no objective text");
            return;
        }
        var shown = new List<string>();
        foreach (var typeName in new[] { "TMPro.TMP_Text, Unity.TextMeshPro", "UnityEngine.UI.Text, UnityEngine.UI" })
        {
            Type t = Type.GetType(typeName);
            if (t == null) continue;
            var prop = t.GetProperty("text");
            if (prop == null) continue;
            foreach (var root in SceneManager.GetActiveScene().GetRootGameObjects())
                foreach (Component c in root.GetComponentsInChildren(t, false))
                {
                    var comp = c as Behaviour;
                    if (comp != null && !comp.isActiveAndEnabled) continue;
                    string text = prop.GetValue(c) as string;
                    if (string.IsNullOrWhiteSpace(text)) continue;
                    shown.Add(text);
                }
        }
        if (shown.Count == 0)
        {
            Grade(4, "objective_shown", "fail", "objectives exist (" + needles.Count + " text(s)) but no populated UI text is on screen");
            return;
        }
        // Match loosely: an objective line on the HUD is usually a prefix/word-subset of the description.
        foreach (string needle in needles)
        {
            string head = needle.Length > 24 ? needle.Substring(0, 24) : needle;
            if (shown.Any(s => s.IndexOf(head, StringComparison.OrdinalIgnoreCase) >= 0))
            {
                Grade(4, "objective_shown", "pass", "objective text \"" + head + "\" is on a live UI text component");
                return;
            }
        }
        Grade(4, "objective_shown", "fail", "UI text is present (" + shown.Count + " component(s)) but none shows an objective or the mission title");
    }

    private void GradeLayout()
    {
        var exp = ReadExpectationNames();
        var placed = new List<Vector3>();
        foreach (var t in AllTransforms())
            foreach (string name in exp)
                if (t.name.StartsWith(name + "_", StringComparison.Ordinal)) { placed.Add(t.position); break; }
        _report.entity_instances = placed.Count;
        if (placed.Count < 4)
        {
            Grade(7, "layout_structured", "unmeasurable", placed.Count + " spawned instance(s); need 4+ to judge layout");
            return;
        }
        int near = placed.Count(p => new Vector2(p.x, p.z).magnitude < 2f);
        _report.entity_instances_near_origin = near;
        // Distinct 2-unit grid cells: a pile occupies one, a laid-out scene many.
        int cells = placed.Select(p => (Mathf.FloorToInt(p.x / 2f), Mathf.FloorToInt(p.z / 2f))).Distinct().Count();
        float nearFrac = near / (float)placed.Count;
        bool piled = nearFrac > 0.5f || cells < Mathf.Max(2, placed.Count / 4);
        if (piled)
            Grade(7, "layout_structured", "fail", near + "/" + placed.Count + " instances within 2 m of the origin; " + cells + " distinct 2 m cells");
        else
            Grade(7, "layout_structured", "pass", placed.Count + " instances over " + cells + " distinct 2 m cells, " + near + " near origin");
    }

    private IEnumerator CheckLose(GameObject player)
    {
        object health = null;
        if (player != null)
            foreach (var c in player.GetComponents<Component>())
                if (c != null && c.GetType().GetEvent("OnDeath") != null) { health = c; break; }
        if (health == null) health = FindComponentWithEvent("OnDeath");
        if (health == null)
        {
            Grade(6, "lose_triggers", "fail", "no Health component in the scene");
            yield break;
        }
        bool died = false;
        try
        {
            var ev = health.GetType().GetEvent("OnDeath");
            if (ev == null) { Grade(6, "lose_triggers", "fail", "Health has no OnDeath event"); yield break; }
            Action handler = () => died = true;
            ev.AddEventHandler(health, handler);
        }
        catch (Exception ex)
        {
            Grade(6, "lose_triggers", "unmeasurable", "could not hook OnDeath: " + ex.Message);
            yield break;
        }
        var take = health.GetType().GetMethod("TakeDamage", new[] { typeof(float) });
        if (take == null) { Grade(6, "lose_triggers", "unmeasurable", "Health has no TakeDamage(float)"); yield break; }
        float max = 100f;
        var maxProp = health.GetType().GetProperty("MaxHealth");
        if (maxProp != null) max = Convert.ToSingle(maxProp.GetValue(health));
        // Lives restore health after a death, so keep dealing lethal damage
        // until OnDeath fires or the attempt cap is hit.
        int attempts = 0;
        while (!died && attempts < 20)
        {
            try { take.Invoke(health, new object[] { max * 10f }); }
            catch (Exception ex) { _report.notes.Add("TakeDamage threw: " + ex.Message); break; }
            attempts++;
            yield return new WaitForFixedUpdate();
            yield return new WaitForFixedUpdate();
        }
        _report.death_event_fired = died;
        if (died)
            Grade(6, "lose_triggers", "pass", "OnDeath fired after " + attempts + " lethal hit(s) (forced damage; proves the lose path, not that play can reach it)");
        else
            Grade(6, "lose_triggers", "fail", "OnDeath never fired after " + attempts + " lethal hits");
    }

    // ── Lookup helpers ───────────────────────────────────────────────────

    private static GameObject FindPlayer()
    {
        try { return GameObject.FindGameObjectWithTag("Player"); }
        catch (UnityException) { return null; }
    }

    private static Camera FindCamera()
    {
        Camera cam = Camera.main;
        if (cam != null) return cam;
        foreach (var c in UnityEngine.Object.FindObjectsByType<Camera>(FindObjectsSortMode.None))
            if (c.isActiveAndEnabled) return c;
        return null;
    }

    private static List<Transform> AllTransforms()
    {
        var result = new List<Transform>();
        foreach (var root in SceneManager.GetActiveScene().GetRootGameObjects())
            result.AddRange(root.GetComponentsInChildren<Transform>(true));
        return result;
    }

    // Generated class names vary per project (PlayerHealth,
    // GarageInfiltrationObjectives ...), so find the micro by its public
    // event contract, never by type name.
    private static object FindComponentWithEvent(string eventName)
    {
        foreach (var root in SceneManager.GetActiveScene().GetRootGameObjects())
            foreach (var c in root.GetComponentsInChildren<Component>(true))
                if (c != null && c.GetType().GetEvent(eventName) != null) return c;
        return null;
    }

    private static bool TryBounds(GameObject go, out Bounds bounds)
    {
        bounds = new Bounds(go.transform.position, Vector3.zero);
        bool any = false;
        foreach (var r in go.GetComponentsInChildren<Renderer>())
        {
            if (!any) { bounds = r.bounds; any = true; }
            else bounds.Encapsulate(r.bounds);
        }
        return any;
    }

    private static bool ReadBool(object o, string prop)
    {
        try { return (bool)o.GetType().GetProperty(prop).GetValue(o); }
        catch (Exception) { return false; }
    }

    private static string ReadString(object o, string prop)
    {
        try { return o.GetType().GetProperty(prop).GetValue(o) as string; }
        catch (Exception) { return null; }
    }

    private static List<string> ReadExpectationNames()
    {
        var names = new List<string>();
        try
        {
            string path = Path.Combine(ProjectRoot, "playtest_expectations.json");
            if (!File.Exists(path)) return names;
            var exp = JsonUtility.FromJson<ExpectationsDto>(File.ReadAllText(path));
            if (exp != null && exp.entities != null)
                foreach (var e in exp.entities)
                    if (e.expected_count > 0 || !e.exact) names.Add(e.name);
        }
        catch (Exception) { }
        return names;
    }

    // ── Screenshot (isolated copy camera; see PlayModeSmoke for the dead ends) ──

    private IEnumerator CaptureShot(string filename)
    {
        Camera cam = FindCamera();
        if (cam == null) { _report.notes.Add("no camera for " + filename); yield break; }
        const int width = 640, height = 360;
        var rt = new RenderTexture(width, height, 24);
        var tex = new Texture2D(width, height, TextureFormat.RGB24, false);
        var go = new GameObject("PlayModePlaytestCaptureCamera");
        var prevActive = RenderTexture.active;
        try
        {
            var capture = go.AddComponent<Camera>();
            capture.CopyFrom(cam);
            go.transform.SetPositionAndRotation(cam.transform.position, cam.transform.rotation);
            Type urpData = Type.GetType("UnityEngine.Rendering.Universal.UniversalAdditionalCameraData, " +
                                        "Unity.RenderPipelines.Universal.Runtime");
            if (urpData != null && cam.GetComponent(urpData) != null)
            {
                var d = go.AddComponent(urpData);
                var pp = urpData.GetProperty("renderPostProcessing", BindingFlags.Instance | BindingFlags.Public);
                if (pp != null && pp.CanWrite) pp.SetValue(d, false, null);
            }
            capture.targetTexture = rt;
        }
        catch (Exception ex)
        {
            _report.notes.Add("screenshot setup failed for " + filename + ": " + ex.Message);
            UnityEngine.Object.Destroy(go);
            UnityEngine.Object.Destroy(tex);
            rt.Release();
            UnityEngine.Object.Destroy(rt);
            yield break;
        }
        yield return null;
        yield return null;
        try
        {
            RenderTexture.active = rt;
            tex.ReadPixels(new Rect(0, 0, width, height), 0, 0);
            tex.Apply();
            File.WriteAllBytes(Path.Combine(ProjectRoot, filename), tex.EncodeToPNG());
            _report.screenshots.Add(filename);
        }
        catch (Exception ex) { _report.notes.Add("screenshot read failed for " + filename + ": " + ex.Message); }
        finally
        {
            RenderTexture.active = prevActive;
            UnityEngine.Object.Destroy(go);
            UnityEngine.Object.Destroy(tex);
            rt.Release();
            UnityEngine.Object.Destroy(rt);
        }
    }

    // ── Input System driver, reflection only ─────────────────────────────

    private sealed class InputDriver
    {
        public bool Available { get; private set; }
        public string WhyNot { get; private set; } = "";

        private readonly Type _inputSystem;
        private readonly Type _keyEnum;
        private readonly Type _keyboardState;
        private object _keyboard;
        private MethodInfo _queueKeyboard;
        private object _mouse;
        private MethodInfo _queueMouse;
        private Type _mouseState;
        private Type _mouseButtonEnum;

        public InputDriver(List<string> notes)
        {
            try
            {
                _inputSystem = Type.GetType("UnityEngine.InputSystem.InputSystem, Unity.InputSystem");
                if (_inputSystem == null) { WhyNot = "Unity.InputSystem assembly not loaded"; return; }
                _keyEnum = Type.GetType("UnityEngine.InputSystem.Key, Unity.InputSystem");
                _keyboardState = Type.GetType("UnityEngine.InputSystem.LowLevel.KeyboardState, Unity.InputSystem");
                if (_keyEnum == null || _keyboardState == null) { WhyNot = "Key/KeyboardState types missing"; return; }

                AllowBackgroundInput(notes);

                var kbType = Type.GetType("UnityEngine.InputSystem.Keyboard, Unity.InputSystem");
                _keyboard = kbType.GetProperty("current", BindingFlags.Static | BindingFlags.Public).GetValue(null);
                if (_keyboard == null)
                {
                    _keyboard = AddDevice("Keyboard");
                    notes.Add("no Keyboard device existed; added a virtual one");
                }
                _queueKeyboard = FindQueueStateEvent().MakeGenericMethod(_keyboardState);

                _mouseState = Type.GetType("UnityEngine.InputSystem.LowLevel.MouseState, Unity.InputSystem");
                _mouseButtonEnum = Type.GetType("UnityEngine.InputSystem.LowLevel.MouseButton, Unity.InputSystem");
                var mouseType = Type.GetType("UnityEngine.InputSystem.Mouse, Unity.InputSystem");
                if (_mouseState != null && _mouseButtonEnum != null && mouseType != null)
                {
                    _mouse = mouseType.GetProperty("current", BindingFlags.Static | BindingFlags.Public).GetValue(null);
                    if (_mouse == null)
                    {
                        _mouse = AddDevice("Mouse");
                    }
                    _queueMouse = FindQueueStateEvent().MakeGenericMethod(_mouseState);
                }
                Available = true;
            }
            catch (Exception ex)
            {
                WhyNot = "input setup failed: " + ex.GetType().Name + ": " + ex.Message + " @ " + (ex.StackTrace ?? "").Split('\n')[0].Trim();
                Available = false;
            }
        }

        // AddDevice(string layout, string name = null, string variants = null)
        // in current packages; match on the first parameter, not the arity.
        private MethodInfo FindAddDevice()
        {
            foreach (var m in _inputSystem.GetMethods(BindingFlags.Static | BindingFlags.Public))
            {
                if (m.Name != "AddDevice" || m.IsGenericMethodDefinition) continue;
                var ps = m.GetParameters();
                if (ps.Length >= 1 && ps[0].ParameterType == typeof(string)) return m;
            }
            throw new MissingMethodException("InputSystem.AddDevice(string layout, ...)");
        }

        private object AddDevice(string layout)
        {
            var m = FindAddDevice();
            var args = new object[m.GetParameters().Length];
            args[0] = layout;
            for (int i = 1; i < args.Length; i++) args[i] = null;
            return m.Invoke(null, args);
        }

        private MethodInfo FindQueueStateEvent()
        {
            foreach (var m in _inputSystem.GetMethods(BindingFlags.Static | BindingFlags.Public))
                if (m.Name == "QueueStateEvent" && m.IsGenericMethodDefinition && m.GetParameters().Length == 3)
                    return m;
            throw new MissingMethodException("InputSystem.QueueStateEvent<T>(device, state, time)");
        }

        // In batchmode the player is never focused; with the default
        // background behaviour the Input System resets and ignores devices, so
        // queued key events would be dropped. Best effort, each step guarded.
        private void AllowBackgroundInput(List<string> notes)
        {
            try
            {
                object settings = _inputSystem.GetProperty("settings", BindingFlags.Static | BindingFlags.Public).GetValue(null);
                if (settings == null) return;
                Type st = settings.GetType();
                SetEnum(st, settings, "backgroundBehavior", "IgnoreFocus", notes);
                SetEnum(st, settings, "editorInputBehaviorInPlayMode", "AllDeviceInputAlwaysGoesToGameView", notes);
            }
            catch (Exception ex) { notes.Add("could not relax background input: " + ex.Message); }
        }

        private static void SetEnum(Type owner, object target, string prop, string value, List<string> notes)
        {
            var p = owner.GetProperty(prop);
            if (p == null || !p.CanWrite) { notes.Add("InputSettings." + prop + " not found"); return; }
            try { p.SetValue(target, Enum.Parse(p.PropertyType, value)); }
            catch (Exception ex) { notes.Add("InputSettings." + prop + "=" + value + " failed: " + ex.Message); }
        }

        private string _move = "";
        private string _tap = "";

        // "W", "W+D" ...  Unknown key names are skipped, never fatal. The
        // movement combo stays held until the next SetKeys/Release; a Tap adds
        // one action key on top of it for a single fixed step.
        public void SetKeys(string combo) { _move = combo; Send(); }

        public void Release() { _move = ""; _tap = ""; Send(); }

        public void Tap(string key) { _tap = key; Send(); }

        public void ClearTap()
        {
            if (_tap.Length == 0) return;
            _tap = "";
            Send();
        }

        private void Send()
        {
            if (!Available) return;
            try
            {
                var keys = new List<object>();
                foreach (string name in (_move + "+" + _tap).Split('+'))
                {
                    if (name.Length == 0) continue;
                    try { keys.Add(Enum.Parse(_keyEnum, name)); }
                    catch (ArgumentException) { }
                }
                Array arr = Array.CreateInstance(_keyEnum, keys.Count);
                for (int i = 0; i < keys.Count; i++) arr.SetValue(keys[i], i);
                object state = Activator.CreateInstance(_keyboardState, new object[] { arr });
                _queueKeyboard.Invoke(null, new object[] { _keyboard, state, -1.0 });
            }
            catch (Exception) { Available = false; WhyNot = "queueing keyboard state failed"; }
        }

        public void TapMouse()
        {
            if (!Available || _queueMouse == null) return;
            try
            {
                object state = Activator.CreateInstance(_mouseState);
                var with = _mouseState.GetMethod("WithButton");
                if (with == null) return;
                object left = Enum.Parse(_mouseButtonEnum, "Left");
                state = with.Invoke(state, new object[] { left, true });
                _queueMouse.Invoke(null, new object[] { _mouse, state, -1.0 });
                state = Activator.CreateInstance(_mouseState);
                _queueMouse.Invoke(null, new object[] { _mouse, state, -1.0 });
            }
            catch (Exception) { /* mouse is a bonus; keyboard play continues */ }
        }
    }
}
