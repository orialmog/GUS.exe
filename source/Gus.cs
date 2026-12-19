// Desktop Gus: a 125 pixel old-school computer who lives on your desktop, in the spirit of the old sheep.exe.
// Build with build.cmd. It uses only what comes with Windows (.NET Framework 4.8).
// It reads window positions so it can stand on them. It uses no network and changes no settings or files.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Desktop Gus")]
[assembly: AssemblyVersion("1.0.0.0")]

struct Cell { public int X, Y, W, H, Dx, Dy, Ms; }

/// <summary>One move: a sheet of pictures plus where each sits relative to Gus's feet.</summary>
class Clip
{
    public int[] Pixels; public int Stride; public bool Loop; public List<Cell> Cells = new List<Cell>();

    public static Clip Load(string name)
    {
        Assembly a = Assembly.GetExecutingAssembly(); Clip m = new Clip();
        using (StreamReader r = new StreamReader(a.GetManifestResourceStream(name + ".txt")))
        {
            m.Loop = r.ReadLine().Trim() == "loop"; string line;
            while ((line = r.ReadLine()) != null)
            {
                if (line.Trim() == "") continue;
                int[] v = Array.ConvertAll(line.Trim().Split(' '), int.Parse);
                Cell c = new Cell(); c.X = v[0]; c.Y = v[1]; c.W = v[2]; c.H = v[3]; c.Dx = v[4]; c.Dy = v[5]; c.Ms = v[6]; m.Cells.Add(c);
            }
        }
        using (Bitmap b = new Bitmap(a.GetManifestResourceStream(name + ".png")))
        {
            BitmapData d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppPArgb);
            m.Stride = b.Width; m.Pixels = new int[b.Width * b.Height]; Marshal.Copy(d.Scan0, m.Pixels, 0, m.Pixels.Length); b.UnlockBits(d);
        }
        return m;
    }
}

/// <summary>Something Gus can stand on: the top edge of a window.</summary>
class Ledge { public IntPtr Wnd; public Native.RECT R; }

class Pet : Form
{
    const int Tall = 125, Half = 26;            // standing height; half the distance between the outer feet
    const double Step = 3.2;                     // pixels travelled per walking picture, so the shoes do not slide (STEP in art/draw_gus.py)
    const int Hang = 23;                        // how far the shoes hang below the edge he sits on (DROP in art/draw_gus.py)
    const double TooFast = 1400;                // he rides a window you move; pull it faster than this, in pixels a second, and he falls off
    const double Gravity = 2600, MaxFall = 1500;

    readonly Dictionary<string, Clip> moves = new Dictionary<string, Clip>();
    readonly Random rnd = new Random();
    readonly Timer timer = new Timer();
    readonly Stopwatch clock = Stopwatch.StartNew();
    readonly NotifyIcon tray = new NotifyIcon();
    readonly ContextMenuStrip menu = new ContextMenuStrip();

    string state = "air", clip = "", after = "idle", pending = ""; int dir = 1, cell; double cellMs, stateMs, stateEnd, pendingEnd, walkLeft, last;
    double x, y, vx, vy, fellFrom;              // x,y = the point on the floor between Gus's feet
    IntPtr standing = IntPtr.Zero; Native.RECT standingAt; List<Ledge> ledges = new List<Ledge>(); double ledgeAge = 999;
    double met = -99999, slide; bool leave, shoving, revenge;      // other Guses: when he last met one, his skid after a shove, whether to walk off, to shove, or to shove back
    IntPtr slipped; double slipAt, rideAt, rideX, rideY;      // the window that was pulled from under him, and how fast the one he is on is moving
    bool pressed, dragged, hidden; Point pressAt; double grabX, grabY; readonly Queue<double[]> trail = new Queue<double[]>();
    int cw, ch, ax, ay; IntPtr memDc, dib, bits, oldBmp; int[] canvas;
    readonly string log;                        // only used for testing: --log <file>

    public Pet(string[] args)
    {
        foreach (string n in "idle look wave dance nap teeter air dangle land walk crash sitdown sit standup turnout turnback push shoved".Split(' ')) foreach (string s in new string[] { "L", "R" }) moves[n + s] = Clip.Load(n + s);
        int l = 0, t = 0, r = 0, b = 0;
        foreach (Clip m in moves.Values) foreach (Cell c in m.Cells) { l = Math.Min(l, c.Dx); t = Math.Min(t, c.Dy); r = Math.Max(r, c.Dx + c.W); b = Math.Max(b, c.Dy + c.H); }
        ax = -l; ay = -t; cw = r - l; ch = b - t; canvas = new int[cw * ch];

        Text = Title; FormBorderStyle = FormBorderStyle.None; ShowInTaskbar = false; StartPosition = FormStartPosition.Manual; TopMost = true;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        menu.Items.Add("Wave", null, delegate { Ask("wave"); });
        menu.Items.Add("Dance", null, delegate { Ask("dance"); });
        menu.Items.Add("Sit down", null, delegate { Ask("sit"); });
        menu.Items.Add("Take a nap", null, delegate { Ask("nap"); });
        menu.Items.Add("Drop in from the top", null, delegate { Drop(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Goodbye", null, delegate { Close(); });
        tray.Icon = Icon; tray.Text = Title; tray.ContextMenuStrip = menu; tray.Visible = true;

        int i = Array.IndexOf(args, "--log"); if (i >= 0 && i + 1 < args.Length) log = args[i + 1];
        Drop(); timer.Tick += delegate { Tick(); };
    }

    protected override CreateParams CreateParams
    {
        // layered (see-through edges), tool window (not in Alt+Tab), never takes the keyboard away from what you are doing
        get { CreateParams p = base.CreateParams; p.ExStyle |= 0x80000 | 0x80 | 0x8000000 | 0x8; return p; }
    }
    protected override bool ShowWithoutActivation { get { return true; } }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        if (memDc != IntPtr.Zero) return;
        IntPtr scr = Native.GetDC(IntPtr.Zero); memDc = Native.CreateCompatibleDC(scr);
        Native.BITMAPINFO bi = new Native.BITMAPINFO(); bi.Size = 40; bi.Width = cw; bi.Height = -ch; bi.Planes = 1; bi.BitCount = 32;
        dib = Native.CreateDIBSection(scr, ref bi, 0, out bits, IntPtr.Zero, 0); oldBmp = Native.SelectObject(memDc, dib); Native.ReleaseDC(IntPtr.Zero, scr);
    }
    protected override void OnShown(EventArgs e) { base.OnShown(e); last = clock.Elapsed.TotalMilliseconds; timer.Interval = 15; timer.Start(); }
    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        timer.Stop(); tray.Visible = false; tray.Dispose(); Native.SelectObject(memDc, oldBmp); Native.DeleteObject(dib); Native.DeleteDC(memDc); base.OnFormClosed(e);
    }

    // ---------------------------------------------------------------- what Gus is doing

    void Drop()
    {
        Rectangle s = Screen.FromPoint(Cursor.Position).WorkingArea; x = s.Left + 120 + rnd.Next(Math.Max(1, s.Width - 240)); y = s.Top + 10; vx = vy = 0; dir = rnd.Next(2) * 2 - 1; Fall();
    }
    void Fall() { shoving = revenge = false; standing = IntPtr.Zero; fellFrom = y; Go("air"); }
    void Set(string s, double ms) { state = s; stateMs = 0; stateEnd = ms; clip = ""; }
    void Go(string s) { Stay(s, double.MaxValue); }
    void Stay(string s, double ms)
    {
        bool out_ = s == "walk" && Upright(state), back = state == "walk" && Upright(s);                  // turn towards where he walks, or back towards you, first
        if (out_ || back) { pending = s; pendingEnd = ms; Set(out_ ? "turnout" : "turnback", double.MaxValue); } else Set(s, ms);
    }
    static bool Upright(string s) { return s == "idle" || s == "look" || s == "wave" || s == "dance" || s == "teeter" || s == "sitdown"; }
    void Ask(string s) { if (state == "air" || state == "dangle" || state == "crash") return; Begin(s); }

    static bool Low(string s) { return s == "sit" || s == "nap"; }         // moves done sitting on the edge, legs hanging over it
    /// <summary>How far to sit higher up: nothing over a taskbar or window, but at the very bottom of a screen the legs need room.</summary>
    double Raise()
    {
        double low = Low(state) ? 1 : state == "sitdown" ? cell / (moves["sitdownR"].Cells.Count - 1.0) : state == "standup" ? 1 - cell / (moves["standupR"].Cells.Count - 1.0) : 0;
        return low == 0 || y + Hang + 10 <= Screen.FromPoint(new Point((int)x, (int)y - 40)).Bounds.Bottom ? 0 : low * (Hang + 10);
    }
    /// <summary>Start a move, sitting down or standing up first if it needs that.</summary>
    void Begin(string s)
    {
        if (state == "sitdown" || state == "standup") { if (Low(s) == (state == "sitdown")) after = s; return; }
        if (Low(s) == Low(state)) Stay(s, Length(s)); else { after = s; Go(Low(s) ? "sitdown" : "standup"); }
    }
    double Length(string s) { return s == "nap" ? 14000 + rnd.Next(20000) : s == "sit" ? 6000 + 3000 * rnd.Next(4) : s == "dance" ? 4800 : s == "idle" ? 2000 + 2000 * rnd.Next(3) : s == "look" ? 2000 : 1e9; }

    void Next()
    {
        if (Low(state)) { Begin("idle"); return; }
        double gap = Nearest(0); shoving = false;
        if (leave || Math.Abs(gap) < 75) { dir = gap > 0 ? -1 : 1; leave = false; Go("walk"); walkLeft = 250 + rnd.Next(600); return; }       // said hello, or standing in another Gus: move along
        int n = rnd.Next(100);
        if (n < 57) { if (rnd.Next(100) < 35) dir = -dir; Go("walk"); walkLeft = 150 + rnd.Next(900); }
        else { string s = n < 70 ? "idle" : n < 80 ? "look" : n < 84 ? "wave" : n < 89 ? "dance" : n < 96 ? "sit" : "nap"; Begin(s); }
    }

    void Tick()
    {
        double now = clock.Elapsed.TotalMilliseconds, dt = Math.Min(100, now - last); last = now; stateMs += dt; ledgeAge += dt;
        if (ledgeAge > (state == "air" ? 60 : 200)) { ledges = Native.Ledges(Handle); ledgeAge = 0; CheckFullScreen(); if (!hidden && !menu.Visible && (Low(state) || state == "sitdown")) Native.ToFront(Handle); }

        if (state == "air") Flying(dt / 1000);
        else if (state == "dangle") Follow(now);
        else { Grounded(); if (state == "shoved") Skid(dt / 1000); }

        Animate(dt); Draw();
        timer.Interval = state == "air" || state == "dangle" ? 15 : state == "walk" ? 20 : 33;
    }

    void Animate(double dt)
    {
        string want = state + (dir > 0 ? "R" : "L");
        if (want != clip) { if (clip == "" || clip.Substring(0, clip.Length - 1) != state) { cell = 0; cellMs = 0; } clip = want; return; }
        Clip m = moves[clip]; cellMs += dt;
        while (cellMs >= m.Cells[cell].Ms)
        {
            cellMs -= m.Cells[cell].Ms;
            if (cell + 1 < m.Cells.Count) cell++; else if (m.Loop) cell = 0; else { Finished(); return; }
            if (state == "push" && cell == Hit) { IntPtr who; if (Math.Abs(Nearest(dir, out who)) < Chat) Tell(who, revenge ? ShoveBack : Shove); revenge = false; }
            if (state == "walk") { Walk(); if (state != "walk") return; }
        }
        if (stateMs > stateEnd && cell == 0) Next();
    }

    void Finished()
    {
        if (state == "turnout" || state == "turnback") Set(pending, pendingEnd);
        else if (state == "teeter")
        {
            if (standing != IntPtr.Zero && rnd.Next(100) < 60) { x += dir * (Half + 6); vx = dir * 90; vy = 0; Fall(); }       // oops
            else { dir = -dir; Go("walk"); walkLeft = 200 + rnd.Next(500); }
        }
        else if (state == "push") { leave = true; Stay("idle", 2500); }           // stand there looking pleased, which is how he gets shoved back
        else if (state == "shoved") { if (revenge) { shoving = true; Go("walk"); walkLeft = 320; } else { leave = true; Stay("idle", 600); } }
        else if (state == "sitdown" || state == "standup") Stay(after, Length(after));
        else Stay("idle", 2000);
    }

    // ---------------------------------------------------------------- other Guses

    const string Title = "Desktop Gus"; const double Chat = 140;            // how close they come before they stop
    const int Wave = 0, Dance = 1, Wait = 2, Shove = 3, ShoveBack = 4, Hit = 8;      // what one Gus can tell another; Hit is the picture where a shove lands (HIT in art/draw_gus.py)
    static readonly int Hello = Native.RegisterWindowMessage("DesktopGus.Hello");

    /// <summary>How far away the nearest Gus on the same floor is: minus is to the left. Looks only right (1), only left (-1) or both ways (0).</summary>
    double Nearest(int way) { IntPtr h; return Nearest(way, out h); }
    double Nearest(int way, out IntPtr who)
    {
        double best = 99999; who = IntPtr.Zero;
        for (IntPtr h = IntPtr.Zero; (h = Native.FindWindowEx(IntPtr.Zero, h, null, Title)) != IntPtr.Zero; )
        {
            Native.RECT r; if (h == Handle || !Native.IsWindowVisible(h) || !Native.GetWindowRect(h, out r)) continue;
            double d = r.L + ax - x; if (Math.Abs(r.T + ay - y) > 40 || way != 0 && d * way <= 0) continue;
            if (Math.Abs(d) < Math.Abs(best)) { best = d; who = h; }
        }
        return best;
    }

    /// <summary>Someone is in the way: greet them, or if they have just met, turn round.</summary>
    bool Meet()
    {
        IntPtr who; if (Math.Abs(Nearest(dir, out who)) > Chat) return false;
        if (shoving)
        {
            if (Math.Abs(Nearest(dir)) > 122) return false;                      // not close enough yet
            shoving = false; Go("push"); return true;
        }
        if (clock.ElapsedMilliseconds - met > 15000)
        {
            int n = rnd.Next(100), what = n < 40 ? Wave : n < 60 ? Dance : Wait; Tell(who, what);
            if (what == Wait) { met = clock.ElapsedMilliseconds; shoving = true; revenge = false; walkLeft = Math.Max(walkLeft, 200); Note("up to no good"); return false; }
            Greet(what, dir);
        }
        else if (Math.Abs(Nearest(-dir)) <= Chat || Off(x - dir * Step)) Stay("idle", 2000);       // boxed in: wait
        else { dir = -dir; walkLeft = Math.Max(walkLeft, 200); }
        return true;
    }
    void Tell(IntPtr who, int what) { Native.PostMessage(who, Hello, (IntPtr)what, (IntPtr)(int)x); }
    void Greet(int what, int facing) { met = clock.ElapsedMilliseconds; leave = true; dir = facing; Note("greeting"); Begin(what == Dance ? "dance" : "wave"); }

    /// <summary>Another Gus said or did something to this one, from that spot.</summary>
    void Hear(int what, int from)
    {
        if (state == "air" || state == "dangle" || state == "crash" || state == "shoved") return;
        int facing = from > x ? 1 : -1;
        if (what >= Shove)
        {
            dir = facing; met = clock.ElapsedMilliseconds; slide = 330; leave = shoving = false; revenge = what == Shove && rnd.Next(100) < 45; Note("shoved"); Set("shoved", double.MaxValue); return;
        }
        if (state == "nap" || state == "teeter" || clock.ElapsedMilliseconds - met < 15000) return;        // a sleeping Gus stays asleep
        if (what != Wait) Greet(what, facing); else { met = clock.ElapsedMilliseconds; dir = facing; if (!Low(state)) Stay("idle", 3000); }
    }

    /// <summary>Sliding backwards after a shove: off the edge of a window, or into the next Gus.</summary>
    void Skid(double s)
    {
        double nx = x - dir * slide * s; slide *= Math.Pow(.02, s); if (slide < 8) return;
        dir = -dir; bool wall = Off(nx); dir = -dir; IntPtr who;
        if (Math.Abs(Nearest(-dir, out who)) < 80) { Tell(who, ShoveBack); slide *= .4; }
        if (standing != IntPtr.Zero) { if (nx < standingAt.L || nx > standingAt.R) { x = nx - dir * 6; vx = -dir * 160; vy = -90; Fall(); return; } }
        else { int f = Floor(nx); if (f > y + 2) { x = nx - dir * Half; vx = -dir * 160; vy = -90; Fall(); return; } wall |= f < y - 2; }
        if (wall) slide = 0; else x = nx;
    }

    void Walk()
    {
        if (Meet()) return;
        double nx = x + dir * Step; walkLeft -= Step;
        if (standing != IntPtr.Zero)
        {
            if (nx - Half < standingAt.L && dir < 0 || nx + Half > standingAt.R && dir > 0) { Go("teeter"); return; }
            if (Off(nx)) { dir = -dir; return; }
        }
        else
        {
            if (Off(nx)) { dir = -dir; walkLeft = Math.Max(walkLeft, 200); return; }
            int f = Floor(nx); if (f < y - 2) { dir = -dir; return; }                   // next screen is higher: a wall
            if (f > y + 2) { x = nx + dir * Half; vx = dir * 90; vy = 0; Fall(); return; }  // next screen is lower: a drop
        }
        x = nx; if (walkLeft <= 0) Next();
    }

    /// <summary>Would Gus be past the edge of all screens?</summary>
    bool Off(double px)
    {
        int e = (int)(px + dir * (Half + 18)), mid = (int)y - 40;
        foreach (Screen s in Screen.AllScreens) if (e >= s.Bounds.Left && e < s.Bounds.Right && mid >= s.Bounds.Top && mid < s.Bounds.Bottom) return false;
        foreach (Screen s in Screen.AllScreens) if (e >= s.Bounds.Left && e < s.Bounds.Right && standing == IntPtr.Zero) return false;
        return true;
    }
    int Floor(double px) { return Screen.FromPoint(new Point((int)px, (int)y - 40)).WorkingArea.Bottom; }

    void Grounded()
    {
        if (standing == IntPtr.Zero)
        {
            int f = Floor(x); if (f > y + 2 && state != "crash") { vx = vy = 0; Fall(); } else y = f;
            return;
        }
        Native.RECT r; if (!Native.Standable(standing, out r)) { vx = vy = 0; Fall(); return; }
        int dx = r.L - standingAt.L, dy = r.T - standingAt.T; if (r.R - standingAt.R != dx) dx = 0;     // being resized, not moved
        double now = clock.Elapsed.TotalMilliseconds, gone = Math.Max(1, now - rideAt); rideAt = now;
        if (gone > 250) rideX = rideY = 0; else { rideX = (rideX + dx * 1000 / gone) / 2; rideY = (rideY + dy * 1000 / gone) / 2; }        // smoothed, so one jerky reading does not count
        x += dx; y += dy; standingAt = r;
        if (Math.Sqrt(rideX * rideX + rideY * rideY) > TooFast) { Slip(); return; }
        bool covered = ledgeAge == 0 && Native.Covered(standing, (int)x, r.T, ledges);
        Rectangle area = Screen.FromPoint(new Point((int)x, (int)y)).WorkingArea;
        if (x < r.L || x > r.R || covered || r.T - Tall < area.Top - 8) { vx = vy = 0; Fall(); }
    }

    /// <summary>The window was pulled from under him: he keeps a little of its speed and tumbles past it.</summary>
    void Slip()
    {
        Note("slipped at " + (int)Math.Sqrt(rideX * rideX + rideY * rideY)); slipped = standing; slipAt = clock.Elapsed.TotalMilliseconds;
        vx = Math.Max(-600, Math.Min(600, rideX * .25)); vy = -220; rideX = rideY = 0; Fall();
    }

    void Flying(double s)
    {
        double before = y; vy = Math.Min(MaxFall, vy + Gravity * s); x += vx * s; y += vy * s; vx *= Math.Pow(.5, s); if (y < fellFrom) fellFrom = y;
        Rectangle v = SystemInformation.VirtualScreen; if (x < v.Left + 45) { x = v.Left + 45; vx = Math.Abs(vx) * .5; } if (x > v.Right - 45) { x = v.Right - 45; vx = -Math.Abs(vx) * .5; }
        if (vy <= 0) return;
        Ledge hit = null;
        foreach (Ledge l in ledges)
            if ((l.Wnd != slipped || clock.Elapsed.TotalMilliseconds - slipAt > 900) && l.R.T >= before - 1 && l.R.T <= y && x > l.R.L + 8 && x < l.R.R - 8 && (hit == null || l.R.T < hit.R.T) && !Native.Covered(l.Wnd, (int)x, l.R.T, ledges)
                && l.R.T - Tall >= Screen.FromPoint(new Point((int)x, l.R.T)).WorkingArea.Top) hit = l;
        int f = Floor(x);
        if (hit != null && hit.R.T < f - 20) { standing = hit.Wnd; standingAt = hit.R; y = hit.R.T; }
        else if (y >= f) { standing = IntPtr.Zero; y = f; }
        else return;
        double fell = y - fellFrom; vx = vy = 0; Note("landed after " + (int)fell); Go(fell > 420 ? "crash" : "land");
    }

    // ---------------------------------------------------------------- mouse

    protected override void WndProc(ref Message m)
    {
        if (m.Msg == 0x21) { m.Result = (IntPtr)3; return; }           // a click on Gus never takes focus
        if (m.Msg == Hello && m.Msg != 0) { Hear((int)m.WParam, (int)m.LParam); return; }
        base.WndProc(ref m);
    }
    protected override void OnMouseDown(MouseEventArgs e)
    {
        if (e.Button == MouseButtons.Right) { Native.SetForegroundWindow(Handle); menu.Show(Cursor.Position); return; }
        if (e.Button != MouseButtons.Left) return;
        pressed = true; dragged = false; pressAt = Cursor.Position; grabX = x - pressAt.X; grabY = y - pressAt.Y; Capture = true;
    }
    protected override void OnMouseMove(MouseEventArgs e)
    {
        Point p = Cursor.Position;
        if (pressed && !dragged && Math.Abs(p.X - pressAt.X) + Math.Abs(p.Y - pressAt.Y) > 5) { dragged = true; standing = IntPtr.Zero; trail.Clear(); Go("dangle"); }
    }
    protected override void OnMouseUp(MouseEventArgs e)
    {
        if (e.Button != MouseButtons.Left || !pressed) return;
        pressed = false; Capture = false; if (dragged) LetGo(); else if (state != "air" && state != "crash") Ask(state == "wave" ? "dance" : "wave");
    }
    protected override void OnMouseCaptureChanged(EventArgs e) { base.OnMouseCaptureChanged(e); if (pressed && !Capture) { pressed = false; if (dragged) LetGo(); } }

    void Follow(double now)
    {
        Point p = Cursor.Position; x = p.X + grabX; y = p.Y + grabY; trail.Enqueue(new double[] { now, x, y }); while (trail.Count > 1 && now - trail.Peek()[0] > 110) trail.Dequeue();
    }
    void LetGo()
    {
        vx = vy = 0; double[] a = trail.Count > 0 ? trail.Peek() : null; double t = a == null ? 0 : (last - a[0]) / 1000;
        if (t > .02) { vx = Math.Max(-1600, Math.Min(1600, (x - a[1]) / t)); vy = Math.Max(-1500, Math.Min(900, (y - a[2]) / t)); }   // let go while moving: Gus is thrown
        int f = Floor(x); if (y > f) y = f - 1; if (Math.Abs(vx) > 60) dir = Math.Sign(vx); Fall();
    }

    // ---------------------------------------------------------------- picture

    void CheckFullScreen()
    {
        bool h = Native.FullScreenApp(Handle); if (h == hidden) return;
        hidden = h; Note(h ? "hidden" : "shown"); Native.ShowWindow(Handle, h ? 0 : 8);       // step aside for full-screen games and videos
    }

    void Draw()
    {
        if (hidden || clip == "" || memDc == IntPtr.Zero) return;
        Clip m = moves[clip]; Cell c = m.Cells[Math.Min(cell, m.Cells.Count - 1)];
        Array.Clear(canvas, 0, canvas.Length);
        for (int r = 0; r < c.H; r++) Array.Copy(m.Pixels, (c.Y + r) * m.Stride + c.X, canvas, (ay + c.Dy + r) * cw + ax + c.Dx, c.W);
        Marshal.Copy(canvas, 0, bits, canvas.Length);
        Native.POINT to = new Native.POINT((int)Math.Round(x) - ax, (int)Math.Round(y - Raise()) - ay), from = new Native.POINT(0, 0); Native.SIZE sz = new Native.SIZE(cw, ch);
        Native.BLEND b = new Native.BLEND(); b.Alpha = 255; b.Format = 1;
        bool ok = Native.UpdateLayeredWindow(Handle, IntPtr.Zero, ref to, ref sz, memDc, ref from, 0, ref b, 2);
        if (log != null) Note((ok ? "" : "DRAW FAILED ") + clip + " " + cell);
    }
    void Note(string s) { if (log != null) File.AppendAllText(log, (int)clock.Elapsed.TotalMilliseconds + " " + s + " x=" + (int)x + " y=" + (int)y + " on=" + (standing == IntPtr.Zero ? "floor" : "window") + "\r\n"); }

    [STAThread]
    static void Main(string[] args)
    {
        try { Native.SetProcessDpiAwarenessContext((IntPtr)(-4)); } catch (EntryPointNotFoundException) { }       // 125 means 125 real pixels
        Application.EnableVisualStyles(); Application.Run(new Pet(args));
    }
}

static class Native
{
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; public POINT(int x, int y) { X = x; Y = y; } }
    [StructLayout(LayoutKind.Sequential)] public struct SIZE { public int W, H; public SIZE(int w, int h) { W = w; H = h; } }
    [StructLayout(LayoutKind.Sequential, Pack = 1)] public struct BLEND { public byte Op, Flags, Alpha, Format; }
    [StructLayout(LayoutKind.Sequential)] public struct BITMAPINFO { public int Size, Width, Height; public short Planes, BitCount; public int Compression, SizeImage, XPpm, YPpm, ClrUsed, ClrImportant, Colors; }
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int RegisterWindowMessage(string s);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string cls, string title);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
    delegate bool EnumProc(IntPtr h, IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr p);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr h);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowTextLength(IntPtr h);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int t, int flags);
    /// <summary>In front of the taskbar, without moving or taking the keyboard.</summary>
    public static void ToFront(IntPtr h) { SetWindowPos(h, (IntPtr)(-1), 0, 0, 0, 0, 0x13); }
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr c);
    [DllImport("user32.dll")] public static extern IntPtr GetDC(IntPtr h);
    [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr h, IntPtr dc);
    [DllImport("user32.dll", SetLastError = true)] public static extern bool UpdateLayeredWindow(IntPtr h, IntPtr dst, ref POINT to, ref SIZE s, IntPtr src, ref POINT from, int key, ref BLEND b, int flags);
    [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")] public static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32.dll")] public static extern IntPtr SelectObject(IntPtr dc, IntPtr o);
    [DllImport("gdi32.dll")] public static extern bool DeleteObject(IntPtr o);
    [DllImport("gdi32.dll")] public static extern IntPtr CreateDIBSection(IntPtr dc, ref BITMAPINFO b, uint usage, out IntPtr bits, IntPtr sec, uint off);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int a, out RECT r, int n);
    [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int a, out int v, int n);

    static string Class(IntPtr h) { StringBuilder s = new StringBuilder(64); GetClassName(h, s, 64); return s.ToString(); }
    static bool Shell(string c) { return c == "Progman" || c == "WorkerW" || c == "Shell_TrayWnd" || c == "Shell_SecondaryTrayWnd"; }

    /// <summary>A normal window that is really on screen. Gives its visible outline.</summary>
    public static bool Standable(IntPtr h, out RECT r)
    {
        r = new RECT(); int hid; if (!IsWindowVisible(h) || IsIconic(h)) return false;
        if (DwmGetWindowAttribute(h, 14, out hid, 4) == 0 && hid != 0) return false;               // on another virtual desktop, or suspended
        if (DwmGetWindowAttribute(h, 9, out r, 16) != 0 && !GetWindowRect(h, out r)) return false;
        return r.R - r.L > 120 && r.B - r.T > 40;
    }

    /// <summary>All such windows, front-most first.</summary>
    public static List<Ledge> Ledges(IntPtr self)
    {
        List<Ledge> o = new List<Ledge>();
        EnumWindows(delegate(IntPtr h, IntPtr p)
        {
            RECT r; if (h == self || !IsWindowVisible(h)) return true;
            int ex = GetWindowLong(h, -20); if ((ex & 0x80) != 0 || (ex & 0x20) != 0 || GetWindowTextLength(h) == 0) return true;   // tool windows, click-through overlays
            if (Shell(Class(h)) || !Standable(h, out r)) return true;
            Ledge l = new Ledge(); l.Wnd = h; l.R = r; o.Add(l); return true;
        }, IntPtr.Zero);
        return o;
    }

    /// <summary>Is that spot on the window's top edge behind another window?</summary>
    public static bool Covered(IntPtr h, int x, int y, List<Ledge> all)
    {
        foreach (Ledge l in all) { if (l.Wnd == h) return false; if (x > l.R.L && x < l.R.R && y > l.R.T && y < l.R.B) return true; }
        return false;
    }

    public static bool FullScreenApp(IntPtr self)
    {
        IntPtr f = GetForegroundWindow(); RECT r; if (f == IntPtr.Zero || f == self || IsZoomed(f) || Shell(Class(f)) || !Standable(f, out r)) return false;
        Rectangle s = Screen.FromHandle(f).Bounds; return r.L <= s.Left && r.T <= s.Top && r.R >= s.Right && r.B >= s.Bottom;
    }
}
