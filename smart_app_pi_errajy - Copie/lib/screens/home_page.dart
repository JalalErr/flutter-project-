import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:geolocator/geolocator.dart';
import 'package:http/http.dart' as http;
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class ChatMessage {
  final String text;
  final bool isUser;
  final DateTime time;
  final Uint8List? imageBytes;
  final String? transcription;
  final bool? isDirector;
  final double? directorConfidencePercent;
  final int? facesDetected;
  final String? directorName;
  final String? directorTitle;
  final List<Map<String, dynamic>>? campuses;

  const ChatMessage({
    required this.text,
    required this.isUser,
    required this.time,
    this.imageBytes,
    this.transcription,
    this.isDirector,
    this.directorConfidencePercent,
    this.facesDetected,
    this.directorName,
    this.directorTitle,
    this.campuses,
  });
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  final TextEditingController _messageController = TextEditingController();
  final ScrollController _scrollController = ScrollController();
  final List<ChatMessage> _messages = [];
  final ImagePicker _imagePicker = ImagePicker();
  final AudioRecorder _audioRecorder = AudioRecorder();

  bool _isLoading = false;
  String _loadingLabel = "L'IA réfléchit...";
  bool _isRecording = false;
  int _recordSeconds = 0;
  Timer? _recordTimer;
  String? _customBaseUrl;

  // Détection automatique de l'URL du backend FastAPI
  String get baseUrl {
    if (_customBaseUrl != null && _customBaseUrl!.trim().isNotEmpty) {
      return _customBaseUrl!.trim().replaceAll(RegExp(r'/+$'), '');
    }
    if (kIsWeb) return 'http://localhost:8000';
    return Platform.isAndroid
        ? 'http://10.0.2.2:8000'
        : 'http://localhost:8000';
  }

  @override
  void dispose() {
    _recordTimer?.cancel();
    _audioRecorder.dispose();
    _messageController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  void _scrollToBottom() {
    Future.delayed(const Duration(milliseconds: 120), () {
      if (!mounted) return;
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _logout() async {
    await Supabase.instance.client.auth.signOut();
  }

  void _showSnack(String message, {bool isError = true}) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: isError ? Colors.red.shade700 : Colors.teal.shade700,
      ),
    );
  }

  Map<String, dynamic> _decodeJson(http.Response response) {
    return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
  }

  // --- CONFIGURATION SERVEUR BACKEND ---

  Future<void> _openServerSettings() async {
    final controller = TextEditingController(text: baseUrl);
    String? statusText;
    bool checking = false;

    await showDialog<void>(
      context: context,
      builder: (dialogCtx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: const Text('Serveur Backend IA'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                controller: controller,
                decoration: const InputDecoration(
                  labelText: 'URL du serveur FastAPI',
                  hintText: 'http://192.168.1.10:8000',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 8),
              const Text(
                'Émulateur Android : http://10.0.2.2:8000\n'
                'Téléphone physique : http://<IP-PC>:8000',
                style: TextStyle(fontSize: 12, color: Colors.black54),
              ),
              if (statusText != null) ...[
                const SizedBox(height: 10),
                Text(
                  statusText!,
                  style: const TextStyle(fontSize: 12),
                ),
              ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: checking
                  ? null
                  : () async {
                      final url =
                          controller.text.trim().replaceAll(RegExp(r'/+$'), '');
                      setDialogState(() {
                        checking = true;
                        statusText = 'Vérification...';
                      });
                      try {
                        final res = await http
                            .get(Uri.parse('$url/health'))
                            .timeout(const Duration(seconds: 5));
                        if (res.statusCode == 200) {
                          final data = _decodeJson(res);
                          final ready = data['director_detector_ready'] == true;
                          final refs = data['director_reference_count'] ?? 0;
                          setDialogState(() {
                            statusText = ready
                                ? '✅ Connecté — Détecteur directeur prêt ($refs réf.)'
                                : '⚠️ Connecté — Détecteur non prêt : ${data['director_init_error']}';
                          });
                        } else {
                          setDialogState(() {
                            statusText = '❌ Erreur HTTP ${res.statusCode}';
                          });
                        }
                      } catch (e) {
                        setDialogState(() {
                          statusText = '❌ Injoignable : $e';
                        });
                      } finally {
                        setDialogState(() => checking = false);
                      }
                    },
              child: const Text('Tester'),
            ),
            TextButton(
              onPressed: () {
                setState(() => _customBaseUrl = null);
                Navigator.pop(dialogCtx);
              },
              child: const Text('Auto'),
            ),
            FilledButton(
              onPressed: () {
                setState(() => _customBaseUrl = controller.text.trim());
                Navigator.pop(dialogCtx);
                _showSnack('URL serveur mise à jour.', isError: false);
              },
              child: const Text('Enregistrer'),
            ),
          ],
        ),
      ),
    );
    controller.dispose();
  }

  // --- ENVOI MESSAGE TEXTE ---

  Future<void> _sendMessage() async {
    final text = _messageController.text.trim();
    if (text.isEmpty || _isLoading) return;

    setState(() {
      _messages.add(
        ChatMessage(text: text, isUser: true, time: DateTime.now()),
      );
      _isLoading = true;
      _loadingLabel = "L'IA réfléchit...";
    });
    _messageController.clear();
    _scrollToBottom();

    try {
      final response = await http
          .post(
            Uri.parse('$baseUrl/chat'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'message': text}),
          )
          .timeout(const Duration(seconds: 120));

      if (response.statusCode == 200) {
        final data = _decodeJson(response);
        if (!mounted) return;
        setState(() {
          _messages.add(
            ChatMessage(
              text: (data['response'] ?? 'Réponse vide.').toString(),
              isUser: false,
              time: DateTime.now(),
            ),
          );
        });
      } else {
        _showSnack('Erreur serveur (${response.statusCode}).');
      }
    } catch (_) {
      _showSnack(
        'Impossible de joindre le serveur ($baseUrl). Vérifiez que le backend est lancé.',
      );
    } finally {
      if (mounted) setState(() => _isLoading = false);
      _scrollToBottom();
    }
  }

  // --- CAMÉRA / GALERIE + DÉTECTION DU DIRECTEUR DE L'EMSI ---

  Future<void> _showImageSourceSheet() async {
    if (_isLoading) return;
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetCtx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const ListTile(
                title: Text(
                  'Analyser une image / Détecter le Directeur EMSI',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
                subtitle: Text(
                  'Prenez une photo ou choisissez une image de la galerie.',
                ),
              ),
              ListTile(
                leading: const Icon(Icons.photo_camera, color: Colors.teal),
                title: const Text('Prendre une photo (Caméra)'),
                onTap: () {
                  Navigator.pop(sheetCtx);
                  _pickAndSendImage(ImageSource.camera);
                },
              ),
              ListTile(
                leading: const Icon(Icons.photo_library, color: Colors.teal),
                title: const Text('Choisir depuis la galerie'),
                onTap: () {
                  Navigator.pop(sheetCtx);
                  _pickAndSendImage(ImageSource.gallery);
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _pickAndSendImage(ImageSource source) async {
    try {
      final image = await _imagePicker.pickImage(
        source: source,
        maxWidth: 1600,
        maxHeight: 1600,
        imageQuality: 90,
      );
      if (image == null) return;

      final bytes = await image.readAsBytes();
      final customPrompt = _messageController.text.trim();
      final prompt = customPrompt.isNotEmpty
          ? customPrompt
          : "Qui est cette personne sur l'image ?";
      if (customPrompt.isNotEmpty) _messageController.clear();

      if (!mounted) return;
      setState(() {
        _messages.add(
          ChatMessage(
            text: customPrompt.isNotEmpty
                ? customPrompt
                : source == ImageSource.camera
                    ? '[Photo prise avec la caméra]'
                    : '[Image envoyée depuis la galerie]',
            isUser: true,
            imageBytes: bytes,
            time: DateTime.now(),
          ),
        );
        _isLoading = true;
        _loadingLabel = 'Analyse de l\'image & vérification du directeur...';
      });
      _scrollToBottom();

      final request = http.MultipartRequest(
        'POST',
        Uri.parse('$baseUrl/api/chat/vision'),
      );
      request.fields['prompt'] = prompt;
      request.files.add(
        http.MultipartFile.fromBytes(
          'image',
          bytes,
          filename: image.name.isNotEmpty ? image.name : 'image.jpg',
        ),
      );

      final streamedResponse =
          await request.send().timeout(const Duration(seconds: 120));
      final response = await http.Response.fromStream(streamedResponse);

      if (response.statusCode == 200) {
        final data = _decodeJson(response);
        final detection = data['detection'] as Map<String, dynamic>?;
        final isDirector = data['is_director'] as bool?;
        final confidencePct =
            (detection?['confidence_percent'] as num?)?.toDouble();
        final facesDetected = (detection?['faces_detected'] as num?)?.toInt();

        if (!mounted) return;
        setState(() {
          _messages.add(
            ChatMessage(
              text: (data['response'] ?? '').toString(),
              isUser: false,
              time: DateTime.now(),
              isDirector: isDirector,
              directorConfidencePercent: confidencePct,
              facesDetected: facesDetected,
              directorName: detection?['name'] as String?,
              directorTitle: detection?['title'] as String?,
            ),
          );
        });
      } else {
        _showSnack("Erreur lors de l'analyse d'image (${response.statusCode}).");
      }
    } on PlatformException catch (e) {
      _showSnack(
        'Permission ou accès ${source == ImageSource.camera ? "caméra" : "galerie"} refusé : ${e.message ?? e.code}',
      );
    } catch (_) {
      _showSnack("Erreur lors de l'envoi de l'image vers $baseUrl.");
    } finally {
      if (mounted) setState(() => _isLoading = false);
      _scrollToBottom();
    }
  }

  // --- MICROPHONE (ENREGISTREMENT VOCAL) ---

  void _startRecordTimer() {
    _recordTimer?.cancel();
    _recordSeconds = 0;
    _recordTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      setState(() => _recordSeconds++);
    });
  }

  void _stopRecordTimer() {
    _recordTimer?.cancel();
    _recordTimer = null;
  }

  String _formatDuration(int totalSeconds) {
    final m = (totalSeconds ~/ 60).toString().padLeft(2, '0');
    final s = (totalSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  Future<void> _toggleRecording() async {
    if (_isLoading) return;
    try {
      if (_isRecording) {
        final path = await _audioRecorder.stop();
        _stopRecordTimer();
        setState(() => _isRecording = false);
        if (path != null && path.isNotEmpty) {
          await _sendAudio(path);
        }
      } else {
        final hasPermission = await _audioRecorder.hasPermission();
        if (!hasPermission) {
          _showSnack(
            'Permission microphone refusée. Activez-la dans les paramètres.',
          );
          return;
        }
        String recordPath = '';
        RecordConfig config = const RecordConfig();
        if (kIsWeb) {
          config = const RecordConfig(encoder: AudioEncoder.wav);
        } else {
          final dir = await getTemporaryDirectory();
          recordPath =
              '${dir.path}/audio_${DateTime.now().millisecondsSinceEpoch}.m4a';
        }
        await _audioRecorder.start(config, path: recordPath);
        setState(() => _isRecording = true);
        _startRecordTimer();
      }
    } catch (e) {
      _stopRecordTimer();
      if (mounted) setState(() => _isRecording = false);
      _showSnack('Erreur avec le microphone : $e');
    }
  }

  Future<void> _cancelRecording() async {
    try {
      if (_isRecording) {
        await _audioRecorder.stop();
      }
    } catch (_) {
      // ignore
    } finally {
      _stopRecordTimer();
      if (mounted) {
        setState(() {
          _isRecording = false;
          _recordSeconds = 0;
        });
      }
    }
  }

  Future<void> _sendAudio(String path) async {
    setState(() {
      _messages.add(
        ChatMessage(
          text: '[Audio vocal (${_formatDuration(_recordSeconds)})]',
          isUser: true,
          time: DateTime.now(),
        ),
      );
      _isLoading = true;
      _loadingLabel = 'Transcription vocale & réponse...';
    });
    _scrollToBottom();

    try {
      final request = http.MultipartRequest(
        'POST',
        Uri.parse('$baseUrl/api/chat/audio'),
      );

      if (kIsWeb) {
        final blobRes = await http.get(Uri.parse(path));
        request.files.add(
          http.MultipartFile.fromBytes(
            'audio',
            blobRes.bodyBytes,
            filename: 'audio.wav',
          ),
        );
      } else {
        request.files.add(
          await http.MultipartFile.fromPath('audio', path),
        );
      }

      final streamedResponse =
          await request.send().timeout(const Duration(seconds: 120));
      final response = await http.Response.fromStream(streamedResponse);

      if (response.statusCode == 200) {
        final data = _decodeJson(response);
        final transcription = (data['transcription'] ?? '').toString().trim();
        if (!mounted) return;
        setState(() {
          _messages.add(
            ChatMessage(
              text: (data['response'] ?? '').toString(),
              transcription: transcription.isNotEmpty ? transcription : null,
              isUser: false,
              time: DateTime.now(),
            ),
          );
        });
      } else {
        _showSnack("Erreur lors du traitement audio (${response.statusCode}).");
      }
    } catch (_) {
      _showSnack("Impossible d'envoyer l'audio vers $baseUrl.");
    } finally {
      if (mounted) {
        setState(() {
          _isLoading = false;
          _recordSeconds = 0;
        });
      }
      _scrollToBottom();
    }
  }

  // --- GPS (LOCALISATION & CAMPUS EMSI LE PLUS PROCHE) ---

  Future<void> _sendGpsLocation() async {
    if (_isLoading) return;
    setState(() {
      _isLoading = true;
      _loadingLabel = 'Récupération de la position GPS...';
    });

    try {
      final serviceEnabled = await Geolocator.isLocationServiceEnabled();
      if (!serviceEnabled) {
        _showSnack(
          'Le GPS est désactivé. Activez la localisation sur votre appareil.',
        );
        return;
      }

      LocationPermission permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
        if (permission == LocationPermission.denied) {
          _showSnack('Permission GPS refusée.');
          return;
        }
      }
      if (permission == LocationPermission.deniedForever) {
        _showSnack(
          'Permission GPS refusée définitivement. Activez-la dans les paramètres.',
        );
        return;
      }

      final position = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.high,
          timeLimit: Duration(seconds: 15),
        ),
      );

      if (!mounted) return;
      setState(() {
        _messages.add(
          ChatMessage(
            text:
                '📍 Position GPS : ${position.latitude.toStringAsFixed(5)}, ${position.longitude.toStringAsFixed(5)}',
            isUser: true,
            time: DateTime.now(),
          ),
        );
        _loadingLabel = 'Recherche du campus EMSI le plus proche...';
      });
      _scrollToBottom();

      final response = await http
          .post(
            Uri.parse('$baseUrl/api/chat/location'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'latitude': position.latitude,
              'longitude': position.longitude,
            }),
          )
          .timeout(const Duration(seconds: 20));

      if (response.statusCode == 200) {
        final data = _decodeJson(response);
        final rawCampuses = data['campuses'] as List<dynamic>?;
        final campuses = rawCampuses
            ?.map((e) => Map<String, dynamic>.from(e as Map))
            .toList();

        if (!mounted) return;
        setState(() {
          _messages.add(
            ChatMessage(
              text: (data['response'] ?? '').toString(),
              isUser: false,
              time: DateTime.now(),
              campuses: campuses,
            ),
          );
        });
      } else {
        _showSnack('Erreur serveur GPS (${response.statusCode}).');
      }
    } on TimeoutException {
      _showSnack('Délai dépassé lors de la récupération du signal GPS.');
    } catch (e) {
      _showSnack('Erreur GPS : $e');
    } finally {
      if (mounted) setState(() => _isLoading = false);
      _scrollToBottom();
    }
  }

  @override
  Widget build(BuildContext context) {
    final user = Supabase.instance.client.auth.currentUser;
    final name = user?.userMetadata?['display_name'] ?? 'Étudiant EMSI';

    return Scaffold(
      backgroundColor: const Color(0xFFECE5DD),
      appBar: AppBar(
        title: const Text('EMSI Chatbot IA'),
        backgroundColor: Colors.teal,
        foregroundColor: Colors.white,
        actions: [
          IconButton(
            tooltip: 'Campus EMSI le plus proche (GPS)',
            icon: const Icon(Icons.my_location),
            onPressed: _isLoading ? null : _sendGpsLocation,
          ),
        ],
      ),
      drawer: Drawer(
        child: ListView(
          padding: EdgeInsets.zero,
          children: [
            DrawerHeader(
              decoration: const BoxDecoration(color: Colors.teal),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const CircleAvatar(
                    radius: 35,
                    backgroundColor: Colors.white,
                    backgroundImage: AssetImage('assets/images/avatar.JPG'),
                  ),
                  const SizedBox(height: 10),
                  Text(
                    name.toString(),
                    style: const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  Text(
                    user?.email ?? '',
                    style: const TextStyle(
                      color: Colors.white70,
                      fontSize: 12,
                    ),
                  ),
                ],
              ),
            ),
            ListTile(
              leading: const Icon(Icons.my_location, color: Colors.teal),
              title: const Text('Campus EMSI le plus proche'),
              onTap: () {
                Navigator.pop(context);
                _sendGpsLocation();
              },
            ),
            ListTile(
              leading: const Icon(Icons.photo_camera, color: Colors.teal),
              title: const Text('Détecter le Directeur EMSI'),
              onTap: () {
                Navigator.pop(context);
                _showImageSourceSheet();
              },
            ),
            ListTile(
              leading: const Icon(Icons.settings_ethernet, color: Colors.teal),
              title: const Text('Serveur backend IA'),
              subtitle: Text(baseUrl, style: const TextStyle(fontSize: 11)),
              onTap: () {
                Navigator.pop(context);
                _openServerSettings();
              },
            ),
            const Divider(),
            ListTile(
              leading: const Icon(Icons.logout),
              title: const Text('Déconnexion'),
              onTap: () {
                Navigator.pop(context);
                _logout();
              },
            ),
          ],
        ),
      ),
      body: Column(
        children: [
          Expanded(
            child: _messages.isEmpty
                ? _buildEmptyState()
                : ListView.builder(
                    controller: _scrollController,
                    padding: const EdgeInsets.all(10),
                    itemCount: _messages.length,
                    itemBuilder: (context, index) =>
                        ChatBubble(message: _messages[index]),
                  ),
          ),
          if (_isLoading)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: Colors.teal,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      _loadingLabel,
                      style: const TextStyle(
                        fontStyle: FontStyle.italic,
                        color: Colors.black54,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          if (_isRecording) _buildRecordingBanner(),
          _buildMessageInput(),
        ],
      ),
    );
  }

  Widget _buildEmptyState() {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Card(
          elevation: 1,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.school, size: 48, color: Colors.teal),
                const SizedBox(height: 12),
                const Text(
                  'Assistant Intelligent EMSI',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 12),
                const Text(
                  'Posez une question ou utilisez les capteurs intégrés :',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Colors.black54),
                ),
                const SizedBox(height: 14),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  alignment: WrapAlignment.center,
                  children: [
                    ActionChip(
                      avatar: const Icon(Icons.photo_camera, size: 18),
                      label: const Text('Caméra / Directeur'),
                      onPressed: _showImageSourceSheet,
                    ),
                    ActionChip(
                      avatar: const Icon(Icons.mic, size: 18),
                      label: const Text('Micro'),
                      onPressed: _toggleRecording,
                    ),
                    ActionChip(
                      avatar: const Icon(Icons.my_location, size: 18),
                      label: const Text('GPS Campus'),
                      onPressed: _sendGpsLocation,
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildRecordingBanner() {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      color: Colors.red.shade50,
      child: Row(
        children: [
          const Icon(Icons.fiber_manual_record, color: Colors.red, size: 16),
          const SizedBox(width: 8),
          Text(
            'Enregistrement en cours... ${_formatDuration(_recordSeconds)}',
            style: TextStyle(
              color: Colors.red.shade800,
              fontWeight: FontWeight.w600,
            ),
          ),
          const Spacer(),
          TextButton(
            onPressed: _cancelRecording,
            child: const Text('Annuler'),
          ),
        ],
      ),
    );
  }

  Widget _buildMessageInput() {
    return SafeArea(
      top: false,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 6),
        color: Colors.white,
        child: Row(
          children: [
            IconButton(
              tooltip: 'Caméra ou galerie',
              icon: const Icon(Icons.camera_alt, color: Colors.teal),
              onPressed: _isLoading ? null : _showImageSourceSheet,
            ),
            IconButton(
              tooltip: 'Localisation GPS',
              icon: const Icon(Icons.location_on, color: Colors.teal),
              onPressed: _isLoading ? null : _sendGpsLocation,
            ),
            Expanded(
              child: TextField(
                controller: _messageController,
                enabled: !_isRecording,
                onSubmitted: (_) => _sendMessage(),
                decoration: InputDecoration(
                  hintText: _isRecording
                      ? 'Enregistrement...'
                      : 'Écrire un message...',
                  filled: true,
                  fillColor: Colors.grey[100],
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(25),
                    borderSide: BorderSide.none,
                  ),
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 10,
                  ),
                ),
              ),
            ),
            IconButton(
              tooltip: _isRecording ? 'Arrêter et envoyer' : 'Message vocal',
              icon: Icon(
                _isRecording ? Icons.stop_circle : Icons.mic,
                color: _isRecording ? Colors.red : Colors.teal,
              ),
              onPressed: _isLoading ? null : _toggleRecording,
            ),
            IconButton(
              tooltip: 'Envoyer',
              icon: const Icon(Icons.send, color: Colors.teal),
              onPressed: (_isLoading || _isRecording) ? null : _sendMessage,
            ),
          ],
        ),
      ),
    );
  }
}

class ChatBubble extends StatelessWidget {
  final ChatMessage message;

  const ChatBubble({super.key, required this.message});

  @override
  Widget build(BuildContext context) {
    final isUser = message.isUser;
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.of(context).size.width * 0.82,
        ),
        decoration: BoxDecoration(
          color: isUser ? const Color(0xFFE7FFDB) : Colors.white,
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(12),
            topRight: const Radius.circular(12),
            bottomLeft: Radius.circular(isUser ? 12 : 0),
            bottomRight: Radius.circular(isUser ? 0 : 12),
          ),
          boxShadow: const [
            BoxShadow(
              color: Colors.black12,
              blurRadius: 2,
              offset: Offset(0, 1),
            ),
          ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (message.imageBytes != null) ...[
              ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: Image.memory(
                  message.imageBytes!,
                  width: 240,
                  fit: BoxFit.cover,
                ),
              ),
              const SizedBox(height: 6),
            ],
            if (message.transcription != null) ...[
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                margin: const EdgeInsets.only(bottom: 6),
                decoration: BoxDecoration(
                  color: Colors.teal.shade50,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.mic, size: 14, color: Colors.teal),
                    const SizedBox(width: 4),
                    Flexible(
                      child: Text(
                        'Transcription : "${message.transcription}"',
                        style: const TextStyle(
                          fontSize: 12,
                          fontStyle: FontStyle.italic,
                          color: Colors.teal,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
            if (message.isDirector == true) ...[
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.teal.shade50,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: Colors.teal.shade300),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.verified_user,
                        color: Colors.teal, size: 28),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text(
                            "Directeur de l'EMSI détecté",
                            style: TextStyle(
                              fontWeight: FontWeight.bold,
                              color: Colors.teal,
                            ),
                          ),
                          Text(
                            '${message.directorName ?? "Mohammed El Rhabi"} — '
                            '${message.directorTitle ?? "Directeur Général de l'EMSI"}',
                            style: const TextStyle(fontSize: 12),
                          ),
                          if (message.directorConfidencePercent != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 4),
                              child: Text(
                                'Similarité faciale : ${message.directorConfidencePercent!.toStringAsFixed(1)}%',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w600,
                                  color: Colors.teal.shade800,
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ] else if (message.isDirector == false &&
                message.facesDetected != null) ...[
              Container(
                margin: const EdgeInsets.only(bottom: 6),
                padding:
                    const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: Colors.orange.shade50,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: Colors.orange.shade200),
                ),
                child: Text(
                  message.facesDetected == 0
                      ? 'Aucun visage détecté'
                      : 'Non reconnu comme Directeur EMSI (${message.facesDetected} visage(s))',
                  style: TextStyle(
                    fontSize: 11,
                    color: Colors.orange.shade900,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ),
            ],
            if (message.campuses != null && message.campuses!.isNotEmpty) ...[
              _buildCampusCards(message.campuses!),
            ] else ...[
              Text(
                message.text,
                style: const TextStyle(fontSize: 15, height: 1.35),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildCampusCards(List<Map<String, dynamic>> campuses) {
    final nearest = campuses.first;
    final others = campuses.skip(1).toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: Colors.teal.shade50,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: Colors.teal.shade200),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Icon(Icons.location_on, color: Colors.teal, size: 18),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      '${nearest['name']} (${nearest['distance_km']} km)',
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        color: Colors.teal,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 4),
              Text('${nearest['address']}',
                  style: const TextStyle(fontSize: 12)),
              Text('Tél : ${nearest['phone']}',
                  style: const TextStyle(fontSize: 12)),
              Text('Email : ${nearest['email']}',
                  style: const TextStyle(fontSize: 12)),
            ],
          ),
        ),
        if (others.isNotEmpty) ...[
          const SizedBox(height: 8),
          const Text(
            'Autres campus proches :',
            style: TextStyle(fontSize: 12, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 4),
          ...others.map(
            (c) => Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: Text(
                '• ${c['name']} — ${c['distance_km']} km',
                style: const TextStyle(fontSize: 12),
              ),
            ),
          ),
        ],
      ],
    );
  }
}
