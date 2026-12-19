using System.Diagnostics;
using System.Collections.Concurrent;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace SAME.Client;

internal static class Program
{
    [STAThread]
    static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new ClientWindow());
    }
}

internal sealed class ClientWindow : Form
{
    readonly WebView2 browser = new() { Dock = DockStyle.Fill };
    readonly string root = AppContext.BaseDirectory;
    readonly ConcurrentDictionary<string, Process> running = new();
    string projectPath = "";
    string rscriptPath = "";
    bool fullScreen;
    FormWindowState savedWindowState;
    Rectangle savedWindowBounds;

    string SettingsFile => Path.Combine(root, ".runtime", "client-host.json");

    public ClientWindow()
    {
        Text = "SAME · 空间数据交叉检验平台";
        Size = new Size(1500, 950);
        MinimumSize = new Size(960, 640);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.None;
        Controls.Add(browser);
        Load += async (_, _) => await InitializeBrowser();
        FormClosing += (_, _) =>
        {
            foreach (var process in running.Values.ToArray())
                try { if (!process.HasExited) process.Kill(true); } catch (InvalidOperationException) { }
        };
        Resize += (_, _) => SendWindowState();
    }

    async Task InitializeBrowser()
    {
        try
        {
            if (File.Exists(SettingsFile))
            {
                using var settings = JsonDocument.Parse(File.ReadAllText(SettingsFile));
                projectPath = StringValue(settings.RootElement, "projectPath");
                rscriptPath = StringValue(settings.RootElement, "rscriptPath");
            }
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(root, ".runtime", "webview"));
            await browser.EnsureCoreWebView2Async(environment);
            browser.CoreWebView2.SetVirtualHostNameToFolderMapping("same.local", Path.Combine(root, "wwwroot"), CoreWebView2HostResourceAccessKind.DenyCors);
            browser.CoreWebView2.Settings.AreHostObjectsAllowed = false;
            browser.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = true;
            browser.CoreWebView2.NavigationStarting += (_, args) =>
            {
                if (!args.Uri.StartsWith("https://same.local/", StringComparison.OrdinalIgnoreCase)) args.Cancel = true;
            };
            browser.CoreWebView2.NewWindowRequested += (_, args) => args.Handled = true;
            browser.CoreWebView2.WebMessageReceived += OnMessage;
            SetResultsMapping();
            browser.Source = new Uri("https://same.local/工作台预览.html");
        }
        catch (Exception error)
        {
            MessageBox.Show(this, error.Message, "SAME 启动失败 / Startup failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    static string StringValue(JsonElement payload, string key) => payload.ValueKind == JsonValueKind.Object && payload.TryGetProperty(key, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";

    void Post(object message)
    {
        if (!IsDisposed && browser.CoreWebView2 != null) browser.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(message));
    }

    void LogDiagnostic(string message)
    {
        try
        {
            var directory = Path.Combine(root, ".runtime", "logs");
            Directory.CreateDirectory(directory);
            File.AppendAllText(Path.Combine(directory, "desktop-errors.log"),
                $"[{DateTime.Now:O}] {message}{Environment.NewLine}", Encoding.UTF8);
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    void SaveHostSettings()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(SettingsFile)!);
        File.WriteAllText(SettingsFile, JsonSerializer.Serialize(new { projectPath, rscriptPath }), Encoding.UTF8);
        SetResultsMapping();
    }

    void SetResultsMapping()
    {
        var results = Path.Combine(projectPath, "results");
        if (browser.CoreWebView2 != null && Directory.Exists(results)) browser.CoreWebView2.SetVirtualHostNameToFolderMapping("same-results.local", results, CoreWebView2HostResourceAccessKind.DenyCors);
    }

    async void OnMessage(object? sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if (!args.Source.StartsWith("https://same.local/", StringComparison.OrdinalIgnoreCase)) return;
        string requestId = "";
        string method = "";
        try
        {
            using var document = JsonDocument.Parse(args.WebMessageAsJson);
            var message = document.RootElement;
            var type = StringValue(message, "type");
            if (type == "title") { Text = "SAME · " + StringValue(message, "value"); return; }
            if (type == "window") { WindowAction(StringValue(message, "action")); return; }
            if (type != "rpc") return;
            requestId = StringValue(message, "id");
            method = StringValue(message, "method");
            var payload = message.TryGetProperty("payload", out var input) ? input.Clone() : JsonSerializer.SerializeToElement(new { });
            object? result = await Dispatch(method, payload, requestId);
            if (method == "agent" && result is JsonElement response
                && response.ValueKind == JsonValueKind.Object
                && response.TryGetProperty("status", out var statusValue))
            {
                var completion = statusValue.GetString() switch
                {
                    "interrupted" => "检索完成 · 等待确认公开数据候选",
                    "confirmed" => "候选已确认 · 正在准备下载",
                    "downloaded" => "公开数据已下载并归档到项目/data/rasters",
                    "download_partial" => "部分公开数据已下载；失败项可重试",
                    "cancelled" => "公开数据检索已取消",
                    "needs_input" => "等待补充研究区或检索条件",
                    "no_results" => "没有找到可用的公开数据候选",
                    _ => ""
                };
                if (response.TryGetProperty("analysis_status", out var analysisStatus)
                    && analysisStatus.GetString() == "interrupted")
                    completion = "数据已归档并完成对齐 · 等待确认分析计划";
                if (!string.IsNullOrEmpty(completion))
                    Post(new { type = "progress", message = completion });
            }
            Post(new { type = "rpcResult", id = requestId, ok = true, result });
        }
        catch (Exception error)
        {
            LogDiagnostic($"RPC {method} failed: {error}");
            Post(new { type = "rpcResult", id = requestId, ok = false, error = error.Message });
        }
    }

    async Task<object?> Dispatch(string method, JsonElement payload, string requestId)
    {
        if (method == "cancel")
        {
            var stopped = 0;
            var remaining = 0;
            foreach (var (id, process) in running.ToArray())
            {
                try
                {
                    if (!process.HasExited)
                    {
                        process.Kill(true);
                        try { await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(4)); }
                        catch (TimeoutException) { }
                    }
                    if (process.HasExited)
                    {
                        running.TryRemove(id, out _);
                        stopped++;
                    }
                    else remaining++;
                }
                catch (InvalidOperationException)
                {
                    if (process.HasExited) { running.TryRemove(id, out _); stopped++; }
                    else remaining++;
                }
                catch (System.ComponentModel.Win32Exception)
                {
                    if (process.HasExited) { running.TryRemove(id, out _); stopped++; }
                    else remaining++;
                }
            }
            return new { cancelled = remaining == 0, stopped, remaining };
        }
        if (method == "createTaskFolder")
        {
            if (string.IsNullOrWhiteSpace(projectPath) || !File.Exists(Path.Combine(projectPath, "project.same.json")))
                throw new InvalidOperationException("请先新建或打开 SAME 项目。");
            var taskId = StringValue(payload, "id");
            var taskName = StringValue(payload, "name").Trim();
            var taskKind = StringValue(payload, "kind");
            if (!Regex.IsMatch(taskId, "^[A-Za-z0-9_-]{1,100}$") || string.IsNullOrWhiteSpace(taskName))
                throw new InvalidOperationException("项目任务信息无效，无法创建任务文件夹。");
            if (taskKind is not ("attribute" or "raster" or "geometry"))
                throw new InvalidOperationException("项目任务类型无效。");
            var taskDirectory = Path.Combine(projectPath, "tasks", taskId);
            Directory.CreateDirectory(taskDirectory);
            var metadataPath = Path.Combine(taskDirectory, "task.json");
            if (File.Exists(metadataPath))
            {
                using var existing = JsonDocument.Parse(File.ReadAllText(metadataPath));
                if (StringValue(existing.RootElement, "id") != taskId)
                    throw new IOException("任务文件夹已被其他任务占用。");
            }
            else
            {
                var metadata = JsonSerializer.Serialize(new
                {
                    id = taskId, name = taskName, kind = taskKind,
                    createdAt = DateTimeOffset.UtcNow.ToString("O")
                }, new JsonSerializerOptions { WriteIndented = true });
                File.WriteAllText(metadataPath, metadata, new UTF8Encoding(false));
            }
            return new { folder = Path.Combine("tasks", taskId).Replace('\\', '/') };
        }
        if (method == "downloadProgress")
        {
            var progressId = StringValue(payload, "progressId");
            if (!Guid.TryParse(progressId, out _))
                return new { progressId, status = "idle", items = Array.Empty<object>() };
            var progressPath = Path.Combine(projectPath, ".runtime", "agent", "download-progress.json");
            if (!File.Exists(progressPath))
                return new { progressId, status = "starting", items = Array.Empty<object>() };
            using var progressDocument = JsonDocument.Parse(File.ReadAllText(progressPath));
            var storedProgress = progressDocument.RootElement;
            if (StringValue(storedProgress, "progressId") != progressId)
                return new { progressId, status = "starting", items = Array.Empty<object>() };
            return storedProgress.Clone();
        }
        if (method == "selectRscript")
        {
            using var dialog = new OpenFileDialog { Filter = "Rscript.exe|Rscript.exe", Title = "选择 Rscript.exe" };
            if (dialog.ShowDialog(this) != DialogResult.OK) return null;
            rscriptPath = dialog.FileName;
            SaveHostSettings();
            return new { path = rscriptPath };
        }
        if (method == "openProject")
        {
            var documentsPath = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            var startPath = Directory.Exists(projectPath) ? Path.GetFullPath(projectPath)
                : Directory.Exists(documentsPath) ? documentsPath
                : Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            using var dialog = new FolderBrowserDialog
            {
                Description = "选择包含 project.same.json 的 SAME 项目文件夹 / Select a SAME project folder",
                UseDescriptionForTitle = true,
                ShowNewFolderButton = false,
                SelectedPath = startPath
            };
            if (dialog.ShowDialog(this) != DialogResult.OK) return null;
            var nextPath = Path.GetFullPath(dialog.SelectedPath);
            if (!File.Exists(Path.Combine(nextPath, "project.same.json")))
                throw new InvalidDataException("所选文件夹不是有效的 SAME 项目，缺少 project.same.json / The selected folder is not a valid SAME project folder");
            object result = File.Exists(PythonPath())
                ? await Python("load", new { project = nextPath }, requestId)
                : LoadProjectWithoutPython(nextPath);
            projectPath = nextPath;
            SaveHostSettings();
            return result;
        }
        if (method == "removeData")
            return await Python("remove", new { project = projectPath, id = StringValue(payload, "id") }, requestId);
        if (method == "dataPreviewPage")
            return await Python(method, new { project = projectPath, id = StringValue(payload, "id"),
                offset = payload.TryGetProperty("offset", out var offset) ? offset.GetInt32() : 0,
                pageSize = payload.TryGetProperty("pageSize", out var pageSize) ? pageSize.GetInt32() : 50 }, requestId);
        if (method == "createProject")
        {
            var name = StringValue(payload, "name").Trim();
            if (string.IsNullOrEmpty(name) || name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || name.IndexOfAny("<>:/\\|?*\"".ToCharArray()) >= 0 || name.EndsWith('.') || name.EndsWith(' ') || name is "." or "..") throw new InvalidOperationException("请输入有效的项目名称 / Enter a valid project name");
            var deviceName = name.Split('.')[0].ToUpperInvariant();
            if (deviceName is "CON" or "PRN" or "AUX" or "NUL" || Enumerable.Range(1, 9).Any(number => deviceName == $"COM{number}" || deviceName == $"LPT{number}")) throw new InvalidOperationException("项目名称不能使用 Windows 系统保留名称 / Project name is reserved by Windows");
            var location = StringValue(payload, "location").Trim();
            if (string.IsNullOrWhiteSpace(location) || !Directory.Exists(location))
                throw new DirectoryNotFoundException("请选择一个已经存在的项目父文件夹 / Choose an existing parent folder for the project");
            var nextPath = Path.GetFullPath(Path.Combine(location, name));
            if (Directory.Exists(nextPath) || File.Exists(nextPath))
                throw new IOException("该位置已存在同名项目，请更改项目名称或选择其他文件夹 / A project with this name already exists in the selected folder");
            var result = CreateProject(nextPath, name);
            projectPath = nextPath;
            SaveHostSettings();
            return result;
        }
        if (method == "selectProjectLocation")
        {
            var location = StringValue(payload, "location").Trim();
            var documentsPath = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            var startPath = Directory.Exists(location) ? Path.GetFullPath(location)
                : Directory.Exists(documentsPath) ? documentsPath
                : Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            using var dialog = new FolderBrowserDialog
            {
                Description = "选择项目保存位置 / Choose a parent folder for the project",
                UseDescriptionForTitle = true,
                ShowNewFolderButton = true,
                SelectedPath = startPath
            };
            if (dialog.ShowDialog(this) != DialogResult.OK) return null;
            return new { path = Path.GetFullPath(dialog.SelectedPath) };
        }
        if (method == "init")
        {
            object? project = null;
            if (File.Exists(Path.Combine(projectPath, "project.same.json")))
                project = File.Exists(PythonPath())
                    ? await Python("load", new { project = projectPath }, requestId)
                    : LoadProjectWithoutPython(projectPath);
            return new { version = 3, project, rscriptPath, python = File.Exists(PythonPath()) };
        }
        if (string.IsNullOrEmpty(projectPath)) throw new InvalidOperationException("请先新建或打开项目 / Create or open a project first");
        if (method == "rasterPreview")
        {
            var sourcePath = Path.GetFullPath(StringValue(payload, "path"));
            var projectRoot = Path.GetFullPath(projectPath) + Path.DirectorySeparatorChar;
            if (!sourcePath.StartsWith(projectRoot, StringComparison.OrdinalIgnoreCase) || Path.GetExtension(sourcePath).ToLowerInvariant() is not (".tif" or ".tiff"))
                throw new InvalidOperationException("地图预览仅支持当前项目内的 GeoTIFF 数据 / Map preview supports GeoTIFF files inside the active project");
            var id = StringValue(payload, "id");
            if (id.Length != 20 || id.Any(character => !Uri.IsHexDigit(character)))
                throw new InvalidOperationException("栅格图层标识无效 / Invalid raster layer identifier");
            var previewDirectory = Path.Combine(projectPath, "results", "previews");
            Directory.CreateDirectory(previewDirectory);
            var previewPath = Path.Combine(previewDirectory, id + ".png");
            if (!File.Exists(previewPath)) CreateRasterPreview(sourcePath, previewPath);
            SetResultsMapping();
            return new { url = "https://same-results.local/previews/" + id + ".png" };
        }
        if (method == "vectorPreview")
        {
            var sourcePath = Path.GetFullPath(StringValue(payload, "path"));
            var projectRoot = Path.GetFullPath(projectPath) + Path.DirectorySeparatorChar;
            if (!sourcePath.StartsWith(projectRoot, StringComparison.OrdinalIgnoreCase) || Path.GetExtension(sourcePath).ToLowerInvariant() is not (".shp" or ".gpkg" or ".geojson" or ".json" or ".kml" or ".kmz" or ".gml"))
                throw new InvalidOperationException("矢量预览仅支持当前项目内的 Shapefile、GeoPackage、GeoJSON、KML/KMZ 或 GML 数据");
            var id = StringValue(payload, "id");
            if (id.Length != 20 || id.Any(character => !Uri.IsHexDigit(character)))
                throw new InvalidOperationException("矢量图层标识无效 / Invalid vector layer identifier");
            var result = await Python("vectorPreview", new { project = projectPath, task = new { dataIds = new[] { id } } }, requestId);
            SetResultsMapping();
            return result;
        }
        if (method == "import")
        {
            using var dialog = new OpenFileDialog { Filter = "Supported data|*.csv;*.xlsx;*.xls;*.xlsm;*.tif;*.tiff;*.shp;*.gpkg;*.geojson;*.kml;*.kmz;*.gml", Multiselect = true, Title = "导入项目数据 / Import data" };
            if (dialog.ShowDialog(this) != DialogResult.OK) return null;
            return await Python("import", new { project = projectPath, paths = dialog.FileNames }, requestId);
        }
        if (method is "swipePreview" or "mapPreview")
        {
            var result = await Python(method, new { project = projectPath, task = payload }, requestId);
            SetResultsMapping();
            return result;
        }
        if (method is "run" or "bandwidthGif" or "preprocess" or "categories" or "map" or "agent")
        {
            if (!running.IsEmpty) throw new InvalidOperationException("已有任务正在运行。可先点击“取消当前操作”，等待任务退出后重试。");
            var progress = method switch
            {
                "run" => "正在执行已确认的本地交叉验证算法",
                "bandwidthGif" => "正在生成带宽区间探索 GIF",
                "preprocess" => "正在执行本地数据预处理",
                "categories" => "正在读取类别值",
                "map" => "正在生成地图图层",
                _ => AgentProgress(StringValue(payload, "action"))
            };
            Post(new { type = "progress", message = progress });
            var pythonResult = await Python(method, new { project = projectPath, task = payload, rscript = rscriptPath }, requestId);
            if (method == "bandwidthGif") SetResultsMapping();
            return pythonResult;
        }
        if (method == "save")
        {
            if (File.Exists(PythonPath())) return await Python("save", new { project = projectPath, state = payload }, requestId);
            SaveProjectWithoutPython(payload);
            return new { saved = true };
        }
        if (method is "openArtifact" or "exportReport")
        {
            var artifact = Path.GetFullPath(StringValue(payload, "path"));
            var resultsRoot = Path.GetFullPath(Path.Combine(projectPath, "results")) + Path.DirectorySeparatorChar;
            if (!artifact.StartsWith(resultsRoot, StringComparison.OrdinalIgnoreCase) || !File.Exists(artifact))
                throw new InvalidOperationException("结果文件不在当前项目的结果目录中 / Artifact is outside the project results folder");
            if (method == "exportReport")
            {
                using var dialog = new SaveFileDialog { Filter = "HTML report|*.html", FileName = Path.GetFileName(artifact) };
                if (dialog.ShowDialog(this) == DialogResult.OK && Path.GetFullPath(dialog.FileName) != artifact) File.Copy(artifact, dialog.FileName, true);
            }
            else Process.Start(new ProcessStartInfo("explorer.exe") { ArgumentList = { "/select,", artifact }, UseShellExecute = true });
            return new { opened = true };
        }
        throw new InvalidOperationException("Unsupported client operation: " + method);
    }

    static string AgentProgress(string action) => action switch
    {
        "discover" => "正在解析检索需求并查询公开数据门户",
        "confirm_candidates" or "retry_download" => "正在下载已确认的数据并归档到项目/data/rasters",
        "cancel_candidates" => "正在取消公开数据检索",
        "plan" or "revise" => "正在整理数据交叉验证方案",
        "confirm" => "正在执行已确认的智能体分析工作流",
        "cancel" => "正在结束智能体计划",
        _ => "正在处理智能体工作流"
    };

    string PythonPath()
    {
        var virtualEnvironmentPython = Path.Combine(root, ".venv", "Scripts", "python.exe");
        if (File.Exists(virtualEnvironmentPython)) return virtualEnvironmentPython;
        foreach (var directory in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            var candidate = Path.Combine(directory.Trim('"'), "python.exe");
            if (File.Exists(candidate)) return candidate;
        }
        return virtualEnvironmentPython;
    }

    static void CreateRasterPreview(string sourcePath, string previewPath)
    {
        try
        {
            using var source = Image.FromFile(sourcePath);
            var scale = Math.Min(1d, 1400d / Math.Max(source.Width, source.Height));
            var width = Math.Max(1, (int)Math.Round(source.Width * scale));
            var height = Math.Max(1, (int)Math.Round(source.Height * scale));
            using var thumbnail = new Bitmap(width, height, PixelFormat.Format32bppArgb);
            using (var graphics = Graphics.FromImage(thumbnail))
            {
                graphics.Clear(Color.Transparent);
                graphics.DrawImage(source, new Rectangle(0, 0, width, height));
            }

            var minimum = 255;
            var maximum = 0;
            for (var y = 0; y < height; y += 2)
            for (var x = 0; x < width; x += 2)
            {
                var pixel = thumbnail.GetPixel(x, y);
                var value = (pixel.R + pixel.G + pixel.B) / 3;
                if (value <= 8) continue;
                minimum = Math.Min(minimum, value);
                maximum = Math.Max(maximum, value);
            }

            if (maximum <= minimum) maximum = Math.Min(255, minimum + 1);
            for (var y = 0; y < height; y++)
            for (var x = 0; x < width; x++)
            {
                var pixel = thumbnail.GetPixel(x, y);
                var value = (pixel.R + pixel.G + pixel.B) / 3;
                if (value <= 8)
                {
                    thumbnail.SetPixel(x, y, Color.Transparent);
                    continue;
                }
                var normalized = Math.Clamp((value - minimum) / (double)(maximum - minimum), 0d, 1d);
                var red = (int)(112 + normalized * 135);
                var green = (int)(195 + normalized * 53);
                var blue = (int)(99 + normalized * 15);
                thumbnail.SetPixel(x, y, Color.FromArgb(235, red, green, blue));
            }

            var temporary = previewPath + ".tmp.png";
            thumbnail.Save(temporary, ImageFormat.Png);
            File.Move(temporary, previewPath, true);
        }
        catch (Exception error) when (error is ArgumentException or ExternalException or IOException or OutOfMemoryException)
        {
            throw new InvalidOperationException("无法读取此 GeoTIFF 的单波段图像预览。请确认文件未损坏，且为 Windows 可解码的 TIFF / Could not render this GeoTIFF preview", error);
        }
    }

    static object CreateProject(string projectPath, string name)
    {
        var created = false;
        try
        {
            Directory.CreateDirectory(projectPath);
            created = true;
            foreach (var relative in new[]
            {
                "data/original", "data/attributes", "data/rasters", "data/geometry",
                "data/derived", "data/metadata", "tasks", "results", "reports"
            })
                Directory.CreateDirectory(Path.Combine(projectPath, relative));

            var now = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss+00:00");
            var manifest = new
            {
                schema_version = 1,
                project_id = Guid.NewGuid().ToString(),
                name,
                description = "",
                created_at = now,
                updated_at = now,
                sources = Array.Empty<object>(),
                tasks = Array.Empty<object>()
            };
            var manifestPath = Path.Combine(projectPath, "project.same.json");
            File.WriteAllText(manifestPath, JsonSerializer.Serialize(manifest, new JsonSerializerOptions { WriteIndented = true }), new UTF8Encoding(false));

            return new
            {
                project = name,
                projectLocation = projectPath,
                data = Array.Empty<object>(),
                tasks = Array.Empty<object>(),
                runs = Array.Empty<object>(),
                preprocessHistory = Array.Empty<object>(),
                activeTaskId = "",
                currentDataId = "",
                activeReportId = ""
            };
        }
        catch
        {
            if (created && Directory.Exists(projectPath))
            {
                try { Directory.Delete(projectPath, true); } catch (IOException) { }
            }
            throw;
        }
    }

    static JsonObject LoadProjectWithoutPython(string path)
    {
        var manifestPath = Path.Combine(path, "project.same.json");
        var manifest = JsonNode.Parse(File.ReadAllText(manifestPath)) as JsonObject
            ?? throw new InvalidDataException("SAME 项目清单格式无效 / Invalid SAME project manifest");
        var project = manifest["client_state"]?.DeepClone() as JsonObject ?? new JsonObject();
        project["project"] = manifest["name"]?.GetValue<string>() ?? Path.GetFileName(path);
        project["projectLocation"] = Path.GetFullPath(path);
        project["data"] = new JsonArray();
        project["tasks"] ??= new JsonArray();
        project["runs"] ??= new JsonArray();
        project["preprocessHistory"] ??= new JsonArray();
        project["activeTaskId"] ??= "";
        project["currentDataId"] ??= "";
        project["activeReportId"] ??= "";
        return project;
    }

    void SaveProjectWithoutPython(JsonElement state)
    {
        var manifestPath = Path.Combine(projectPath, "project.same.json");
        var manifest = JsonNode.Parse(File.ReadAllText(manifestPath)) as JsonObject
            ?? throw new InvalidDataException("SAME 项目清单格式无效 / Invalid SAME project manifest");
        manifest["client_state"] = JsonNode.Parse(state.GetRawText());
        manifest["updated_at"] = DateTimeOffset.UtcNow.ToString("yyyy-MM-dd'T'HH:mm:ss+00:00");
        var temporaryPath = manifestPath + ".tmp";
        File.WriteAllText(temporaryPath, manifest.ToJsonString(new JsonSerializerOptions { WriteIndented = true }), new UTF8Encoding(false));
        File.Move(temporaryPath, manifestPath, true);
    }

    async Task<JsonElement> Python(string operation, object payload, string requestId)
    {
        var stage = "resolve-python";
        var output = "";
        var errorOutput = "";
        var started = false;
        var python = PythonPath();
        if (!File.Exists(python)) throw new FileNotFoundException("未找到 Python 环境，请运行 setup_client.bat / Run setup_client.bat first", python);
        var info = new ProcessStartInfo(python) { WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
        info.ArgumentList.Add("-X"); info.ArgumentList.Add("utf8"); info.ArgumentList.Add(Path.Combine(root, "client_bridge.py")); info.ArgumentList.Add(operation);
        info.Environment["PYTHONUTF8"] = "1";
        foreach (var name in new[] { "PROJ_LIB", "PROJ_DATA", "GDAL_DATA" }) info.Environment.Remove(name);
        using var process = new Process { StartInfo = info };
        try
        {
            stage = "start-python-process";
            process.Start();
            started = true;
            if (!running.TryAdd(requestId, process))
            {
                process.Kill(true);
                throw new InvalidOperationException("无法登记当前任务，请重试。");
            }
            stage = "write-stdin";
            await process.StandardInput.WriteAsync(JsonSerializer.Serialize(payload));
            process.StandardInput.Close();
            stage = "read-process-output";
            var outputTask = process.StandardOutput.ReadToEndAsync();
            var errorTask = process.StandardError.ReadToEndAsync();
            await process.WaitForExitAsync();
            output = await outputTask;
            errorOutput = await errorTask;
            if (process.ExitCode != 0) throw new InvalidOperationException(string.IsNullOrWhiteSpace(errorOutput) ? "算法进程已取消或退出 / Algorithm process stopped" : errorOutput);
            stage = "parse-json-response";
            using var response = JsonDocument.Parse(output);
            if (!response.RootElement.TryGetProperty("status", out _) &&
                response.RootElement.TryGetProperty("error", out var issue) &&
                issue.ValueKind is not (JsonValueKind.Null or JsonValueKind.Undefined))
            {
                var message = issue.ValueKind == JsonValueKind.String ? issue.GetString() : issue.GetRawText();
                throw new InvalidOperationException(message);
            }
            return response.RootElement.Clone();
        }
        catch (Exception error)
        {
            var exitCode = "not-started";
            if (started)
                try { exitCode = process.HasExited ? process.ExitCode.ToString() : "running"; }
                catch (InvalidOperationException) { }
            LogDiagnostic($"Python bridge operation={operation}, stage={stage}, exitCode={exitCode}, exception={error}; stdout={output}; stderr={errorOutput}");
            if (error is IOException && started && process.HasExited)
                throw new OperationCanceledException("操作对应的本地进程已退出，通信管道随之关闭。", error);
            throw;
        }
        finally { running.TryRemove(requestId, out _); }
    }

    void WindowAction(string action)
    {
        switch (action)
        {
            case "关闭": Close(); break;
            case "最小化": WindowState = FormWindowState.Minimized; break;
            case "最大化":
                if (fullScreen) { ExitFullScreen(); break; }
                MaximizedBounds = Screen.FromControl(this).WorkingArea;
                WindowState = WindowState == FormWindowState.Maximized ? FormWindowState.Normal : FormWindowState.Maximized;
                break;
            case "全屏":
                if (!fullScreen)
                {
                    savedWindowState = WindowState;
                    savedWindowBounds = Bounds;
                    WindowState = FormWindowState.Normal;
                    Bounds = Screen.FromControl(this).WorkingArea;
                    fullScreen = true;
                }
                else ExitFullScreen();
                break;
            case "退出全屏": ExitFullScreen(); break;
        }
        SendWindowState();
    }

    void ExitFullScreen()
    {
        if (!fullScreen) return;
        fullScreen = false;
        WindowState = FormWindowState.Normal;
        Bounds = savedWindowBounds;
        WindowState = savedWindowState;
    }

    void SendWindowState() => Post(new { type = "windowState", maximized = WindowState == FormWindowState.Maximized, fullScreen });
}
