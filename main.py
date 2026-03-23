import shutil
import sys
import os
import cv2
import sqlite3
import time
from datetime import datetime
from PyQt6.QtWidgets import (
    QApplication,
    QGestureEvent,
    QMainWindow,
    QPinchGesture,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QComboBox,
    QLineEdit,
    QGraphicsView,
    QGraphicsScene,
    QFileDialog,
    QMessageBox,
    QProgressDialog,
    QDialog,
    QSplashScreen,
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QColor,
    QIntValidator,
    QPainter,
    QPixmap,
    QImage,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
)
from dotenv import load_dotenv


def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller"""
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = getattr(sys, "_MEIPASS", os.path.abspath("."))
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)


# NEW: Tell dotenv to look inside the bundled folder
env_path = resource_path(".env")
load_dotenv(dotenv_path=env_path)

# --- Configuration ---
NETWORK_BASE_FOLDER = os.getenv("NETWORK_BASE_FOLDER", "")

# Define the path to the database file on the network
DB_BASE_PATH = os.getenv("DB_PATH", "")
DB_PATH = os.path.join(DB_BASE_PATH, "stamps_database.db")

TYPE_FOLDERS_MAP = {
    "Rubber Stamp": "New Rubber Stamp Part Marking",
    "Masking": "Masking Photos",
    "Dot Peen": "New Dot Peen Part Marking",
    "Laser": "New Laser Part Marking",
}


class ZoomableGraphicsView(QGraphicsView):
    """Custom Graphics View to handle image display and zooming."""

    # Create a custom signal to send the file paths back to the main window
    files_dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        graphics_scene = QGraphicsScene(self)
        self.setScene(graphics_scene)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.current_image_item = None

        # CRITICAL: Tell the viewport to accept touch gestures
        view_port = self.viewport()
        if view_port is not None:
            view_port.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
            view_port.grabGesture(Qt.GestureType.PinchGesture)

        # CRITICAL: Tell the viewer to accept drops
        self.setAcceptDrops(True)

        # Set a default background image or color
        self.set_background()

    def set_background(self, text="🚫\nNo Image"):
        """Sets a centered watermark image as the background."""

        # Draw text pixmap
        pixmap = QPixmap(400, 400)
        pixmap.fill(QColor("#eee"))
        painter = QPainter(pixmap)
        painter.setPen(QColor("#000"))
        font = painter.font()
        font.setPointSize(24)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()

        # If the image is huge, scale it down to a reasonable 'watermark' size
        pixmap = pixmap.scaled(
            400,
            400,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        # Apply the background brush
        brush = QBrush(pixmap)
        self.setBackgroundBrush(brush)

    def set_image(self, pixmap):
        """Show photo."""
        # Check if scene is valid
        scene = self.scene()
        if scene is None:
            print("Error: GraphicsScene is not initialized.")
            return

        scene.clear()
        self.set_background("📷")
        self.current_image_item = scene.addPixmap(pixmap)
        self.fitInView(self.current_image_item, Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event):
        """Handle mouse wheel zooming."""
        zoom_in_factor = 1.15
        zoom_out_factor = 1 / zoom_in_factor

        if event is None:
            print("Error: Wheel event is None.")
            return

        if event.angleDelta().y() > 0:
            zoom_factor = zoom_in_factor
        else:
            zoom_factor = zoom_out_factor
        self.scale(zoom_factor, zoom_factor)

    def viewportEvent(self, event):
        """Intercepts gestures before they are treated as normal mouse events."""
        if event is None:
            print("Error: Viewport event is None.")
            return super().viewportEvent(event)

        if event.type() == event.Type.Gesture:
            return self.gestureEvent(event)  # type: ignore
        return super().viewportEvent(event)

    def gestureEvent(self, event: QGestureEvent):
        """Checks if the gesture is a pinch."""
        pinch = event.gesture(Qt.GestureType.PinchGesture)
        if pinch:
            self.pinchTriggered(pinch)  # type: ignore
            return True
        return False

    def pinchTriggered(self, gesture: QPinchGesture):
        """Calculates the zoom factor from the pinch fingers."""
        # Get the change in distance between fingers
        factor = gesture.scaleFactor()

        # Apply the zoom
        self.scale(factor, factor)

        # Optional: You can add your min/max zoom limits here
        # to prevent the user from zooming into a single pixel or zooming out too much.

    # Handle the drag and drop directly inside the viewer
    def dragEnterEvent(self, event: QDragEnterEvent | None):
        if event:
            mime_data = event.mimeData()
            if mime_data is not None and mime_data.hasUrls():
                event.accept()
        else:
            if event:
                event.ignore()

    def dragMoveEvent(self, event):
        # CRITICAL: QGraphicsView requires dragMoveEvent to be accepted
        if event:
            mime_data = event.mimeData()
            if mime_data is not None and mime_data.hasUrls():
                event.accept()
        else:
            if event:
                event.ignore()

    def dropEvent(self, event: QDropEvent | None):
        if event is None or event.mimeData() is None:
            return

        mime_data = event.mimeData()
        if mime_data is None:
            return
        urls = mime_data.urls()
        if urls:
            valid_paths = []
            for url in urls:
                file_path = url.toLocalFile()
                if file_path.lower().endswith((".png", ".jpg", ".jpeg")):
                    valid_paths.append(file_path)

            # 5. Emit the signal to send the valid paths back to PaintPhotoManagerApp
            self.files_dropped.emit(valid_paths)


class PaintPhotoManagerApp(QMainWindow):
    def __init__(self, splash_obj=None):
        super().__init__()
        self.splash = splash_obj

        # 1. Start the loading sequence
        self.update_status("📸 Checking Network Connection...")
        # Check if the network path exists
        if not os.path.exists(NETWORK_BASE_FOLDER):
            self.update_status("Error: Network Drive Not Found!")
            time.sleep(2)  # Let them read the error

        self.update_status("📸 Initializing SQLite Database...")
        self.init_database()

        self.update_status("📸 Loading User Interface...")
        self.setup_ui()  # Move your UI layout code into a function

        self.update_status("📸 Ready!")
        time.sleep(1)  # Give a moment to see the ready status

    def update_status(self, message):
        """Helper to send text to the splash screen if it exists."""
        if self.splash:
            # We add some padding/newlines so the text sits nicely above the bottom edge
            full_msg = f"\n\n{message}\n"
            self.splash.showMessage(
                full_msg,
                Qt.AlignmentFlag.AlignCenter,
                Qt.GlobalColor.white,
            )
            QApplication.processEvents()  # Critical for real-time updates

    def init_database(self):
        """Creates the .db file and the table if they don't exist yet."""
        try:
            # Connect will create the file if it's missing
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            # Create the table with the structure we need
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS rubber_stamp (
                    part_number TEXT PRIMARY KEY, 
                    location TEXT, 
                    box TEXT, 
                    sub_box TEXT,
                    last_updated TIMESTAMP
                )
            """
            )
            conn.commit()
            conn.close()
        except Exception as e:
            QMessageBox.critical(
                self,
                "Database Initialization Error",
                f"Could not connect to network database: {e}",
            )

    def setup_ui(self):
        self.setWindowTitle("Stamp Location & Photo Manager")
        self.resize(850, 750)

        # --- State variables for Multiple Images ---
        self.image_paths = []
        self.current_image_index = -1
        self.temp_files_to_delete = []

        # Main Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)

        # --- Top Search / Part Number Row ---
        search_layout = QHBoxLayout()
        self.part_number_input = QLineEdit()
        self.part_number_input.setPlaceholderText("Enter Part Number...")
        self.part_number_input.textChanged.connect(self.force_part_number_uppercase)
        self.part_number_input.returnPressed.connect(self.search_data)

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Rubber Stamp", "Masking", "Dot Peen", "Laser"])
        self.type_combo.setStyleSheet("background-color: #eee; color: #000;")
        self.type_combo.currentTextChanged.connect(self.toggle_location_visibility)

        self.btn_clear_search = QPushButton("🧹 Clear Search")
        self.btn_clear_search.clicked.connect(self.clear_search_results)

        self.btn_search = QPushButton("🔍 Search")
        self.btn_search.setStyleSheet(
            "background-color: #3498db; color: white; font-weight: bold;"
        )
        self.btn_search.clicked.connect(self.search_data)

        search_layout.addWidget(QLabel("Type:"))
        search_layout.addWidget(self.type_combo)
        search_layout.addWidget(QLabel("Part Number:"))
        search_layout.addWidget(self.part_number_input)
        search_layout.addWidget(self.btn_clear_search)
        search_layout.addWidget(self.btn_search)
        layout.addLayout(search_layout)

        # --- Form Inputs Setup ---
        input_layout = QHBoxLayout()

        self.location_input_label = QLabel("Location:")
        self.location_input = QLineEdit()
        self.location_input.setPlaceholderText("Enter Location...")
        self.location_input.setMaxLength(10)
        self.location_input.textChanged.connect(self.force_location_uppercase)

        self.box_input_label = QLabel("Box:")
        self.box_input = QLineEdit()
        self.box_input.setPlaceholderText("Enter Box...")
        self.box_input.setMaxLength(5)
        self.box_input.setValidator(QIntValidator(1, 99999, self))

        self.sub_box_input_label = QLabel("Sub-Box:")
        self.sub_box_input = QLineEdit()
        self.sub_box_input.setPlaceholderText("Enter Sub-Box...")
        self.sub_box_input.setMaxLength(10)
        self.sub_box_input.textChanged.connect(self.force_sub_box_uppercase)

        input_layout.addWidget(self.location_input_label)
        input_layout.addWidget(self.location_input)
        input_layout.addWidget(self.box_input_label)
        input_layout.addWidget(self.box_input)
        input_layout.addWidget(self.sub_box_input_label)
        input_layout.addWidget(self.sub_box_input)
        layout.addLayout(input_layout)

        self.toggle_location_visibility(self.type_combo.currentText(), at_startup=True)

        # --- Image Viewer ---
        self.viewer = ZoomableGraphicsView()
        # Connect the viewer's drop signal to our new handler method
        self.viewer.files_dropped.connect(self.handle_dropped_images)
        layout.addWidget(self.viewer)

        # --- Image Navigation Layout ---
        nav_layout = QHBoxLayout()
        self.btn_prev = QPushButton("⮜ Previous")
        self.btn_prev.clicked.connect(self.show_prev_image)

        self.lbl_image_counter = QLabel("0 / 0")
        self.lbl_image_counter.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_next = QPushButton("Next ⮞")
        self.btn_next.clicked.connect(self.show_next_image)

        nav_layout.addWidget(self.btn_prev)
        nav_layout.addWidget(self.lbl_image_counter)
        nav_layout.addWidget(self.btn_next)
        layout.addLayout(nav_layout)

        self.update_nav_ui()  # Initialize disabled state

        # --- Action Buttons ---
        btn_layout = QHBoxLayout()

        self.btn_camera = QPushButton("📸 Take Photo")
        self.btn_camera.clicked.connect(self.open_camera)

        self.btn_browse = QPushButton("📂 Browse Files")
        self.btn_browse.clicked.connect(self.browse_files)

        self.btn_remove_current_img = QPushButton("🗑️ Remove CURRENT Image")
        self.btn_remove_current_img.clicked.connect(self.remove_current_image)

        self.btn_remove_img = QPushButton("🗑️ Clear ALL Images")
        self.btn_remove_img.clicked.connect(self.remove_all_images)

        self.btn_save = QPushButton("💾 Save to DB & Network")
        self.btn_save.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold;"
        )
        self.btn_save.clicked.connect(self.save_data)

        btn_layout.addWidget(self.btn_camera)
        btn_layout.addWidget(self.btn_browse)
        btn_layout.addWidget(self.btn_remove_current_img)
        btn_layout.addWidget(self.btn_remove_img)
        btn_layout.addWidget(self.btn_save)
        layout.addLayout(btn_layout)

        # --- Apply Global Styles ---
        self.setStyleSheet(
            """
            /* Set background for the entire main window */
            QMainWindow {
                background-color: #e1e4e8; 
            }

            /* Style all Labels */
            QLabel {
                font-size: 14pt;
                font-weight: bold;
                color: #2c3e50;
            }

            /* Style all Input Boxes */
            QLineEdit {
                font-size: 14pt;
                padding: 5px;
                background-color: #fff;
                color: #000;
                border: 2px solid #bdc3c7;
                border-radius: 5px;
            }

            /* Style the ComboBox */
            QComboBox {
                width: 200px;
                font-size: 14pt;
                padding: 5px;
                background-color: #fff;
                border: 1px solid #bdc3c7;
                border-radius: 5px;
                color: #000;
            }

            /* Style all Buttons */
            QPushButton {
                font-size: 14pt;
                background-color: #ccc;
                color: #000;
                padding: 10px;
                border-radius: 8px;
                border: 1px solid #999;
            }
            
            QPushButton:hover {
                background-color: #eee;
            }

            QMessageBox {
                background-color: #fff;
                font-size: 14pt;
                color: #000;
            }
        """
        )

    def get_none_image_path(self):
        none_image_path = os.path.join(
            os.path.dirname(__file__), "assets", "images", "none.png"
        )
        return none_image_path if os.path.exists(none_image_path) else None

    def clear_search_results(self):
        """Clears the current search results from the UI and resets state."""
        self.part_number_input.clear()
        self.location_input.clear()
        self.box_input.clear()
        self.sub_box_input.clear()
        self.remove_all_images()

    def show_progress_dialog(self, title, label):
        self.progress = QProgressDialog(label, None, 0, 100, self)
        self.progress.setStyleSheet(
            """
            QProgressDialog {
                background-color: #fff;
            }
        """
        )
        self.progress.setWindowTitle(title)

        # --- NEW: Set the exact width and height in pixels ---
        self.progress.setFixedSize(400, 120)

        self.progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.progress.setCancelButton(None)

        # Setup variables to track the animation
        self.progress_value = 0
        self.progress_step = 2
        self.progress.setValue(self.progress_value)

        # Create a timer to run the animation
        self.progress_timer = QTimer(self)
        self.progress_timer.timeout.connect(self.animate_progress)
        self.progress_timer.start(30)

        self.progress.show()
        QApplication.processEvents()

    def animate_progress(self):
        """This function is called continuously by the QTimer."""
        if hasattr(self, "progress") and self.progress:
            # Move the value
            self.progress_value += self.progress_step

            # If it hits 100, reverse direction (make step negative)
            if self.progress_value >= 100:
                self.progress_value = 100
                self.progress_step = -abs(self.progress_step)

            # If it hits 0, reverse direction (make step positive)
            elif self.progress_value <= 0:
                self.progress_value = 0
                self.progress_step = abs(self.progress_step)

            # Apply the new value
            self.progress.setValue(self.progress_value)

    def close_progress_dialog(self):
        # 1. Always stop the timer first so it doesn't try to update a closed bar
        if hasattr(self, "progress_timer") and self.progress_timer.isActive():
            self.progress_timer.stop()

        # 2. Close and clean up the dialog
        if hasattr(self, "progress") and self.progress:
            self.progress.close()
            self.progress = None

    def toggle_location_visibility(self, current_type, at_startup=False):
        if current_type == "Rubber Stamp":
            self.location_input_label.show()
            self.location_input.show()
            self.box_input_label.show()
            self.box_input.show()
            self.sub_box_input_label.show()
            self.sub_box_input.show()
        else:
            self.location_input_label.hide()
            self.location_input.hide()
            self.box_input_label.hide()
            self.box_input.hide()
            self.sub_box_input_label.hide()
            self.sub_box_input.hide()

        if not at_startup and self.part_number_input.text().strip():
            self.search_data()  # Refresh search results when type changes

    def force_part_number_uppercase(self, text):
        cursor_pos = self.part_number_input.cursorPosition()
        self.part_number_input.setText(text.upper())
        self.part_number_input.setCursorPosition(cursor_pos)

    def force_location_uppercase(self, text):
        cursor_pos = self.location_input.cursorPosition()
        self.location_input.setText(text.upper())
        self.location_input.setCursorPosition(cursor_pos)

    def force_sub_box_uppercase(self, text):
        cursor_pos = self.sub_box_input.cursorPosition()
        self.sub_box_input.setText(text.upper())
        self.sub_box_input.setCursorPosition(cursor_pos)

    # --- Multiple Image Handlers ---
    def add_images_to_viewer(self, file_paths):
        """Adds new images to the list and displays the newest one."""
        if not file_paths:
            return

        # Add new images to the list
        self.image_paths.extend(file_paths)

        # If this is the first time adding images, start at the first one. Otherwise, jump to the first of the newly added images.
        if self.current_image_index == -1:
            self.current_image_index = 0
        else:
            # Jump to the first newly added image
            self.current_image_index = len(self.image_paths) - len(file_paths)
        self.display_current_image()

    def display_current_image(self):
        if not self.image_paths or self.current_image_index < 0:
            viewer_scene = self.viewer.scene()

            if viewer_scene is None:
                print("Error: GraphicsScene is not initialized.")
                return

            viewer_scene.clear()            
            self.update_nav_ui()
            return

        file_path = self.image_paths[self.current_image_index]
        if os.path.exists(file_path):
            pixmap = QPixmap(file_path)
            self.viewer.set_image(pixmap)
        else:
            self.viewer.set_background()

        self.update_nav_ui()

    def update_nav_ui(self):
        total = len(self.image_paths)
        if total == 0:
            self.lbl_image_counter.setText("0 / 0")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
        else:
            current = self.current_image_index + 1
            self.lbl_image_counter.setText(f"{current} / {total}")
            self.btn_prev.setEnabled(self.current_image_index > 0)
            self.btn_next.setEnabled(self.current_image_index < total - 1)

    def show_prev_image(self):
        if self.current_image_index > 0:
            self.current_image_index -= 1
            self.display_current_image()

    def show_next_image(self):
        if self.current_image_index < len(self.image_paths) - 1:
            self.current_image_index += 1
            self.display_current_image()

    def remove_current_image(self):
        """Removes the currently displayed image from the list and updates the viewer."""
        if not self.image_paths or self.current_image_index < 0:
            return

        # Remove the current image path from the list
        removed_image = self.image_paths.pop(self.current_image_index)

        # If the removed image is a temporary camera file, add it to the cleanup list
        if removed_image in self.temp_files_to_delete:
            self.temp_files_to_delete.remove(removed_image)

        # Update the current index
        if self.current_image_index >= len(self.image_paths):
            self.current_image_index = len(self.image_paths) - 1

        # Refresh the viewer
        self.display_current_image()

    def remove_all_images(self):
        """Clears all staged images and deletes temporary camera captures."""
        self.image_paths.clear()
        self.current_image_index = -1

        scene = self.viewer.scene()

        if scene is None:
            print("Error: GraphicsScene is not initialized.")
            return

        scene.clear()
        self.update_nav_ui()

        # Clean up unsaved camera files
        for temp_file in self.temp_files_to_delete:
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except:
                    pass
        self.temp_files_to_delete.clear()

    # --- File/Drop Loaders ---
    def browse_files(self):
        file_paths, _ = QFileDialog.getOpenFileNames(
            self, "Select Images", "", "Images (*.png *.jpg *.jpeg)"
        )
        if file_paths:
            self.add_images_to_viewer(file_paths)

    # This method is called when the ZoomableGraphicsView emits the files_dropped signal
    def handle_dropped_images(self, valid_paths):
        """Receives the list of files from the ZoomableGraphicsView."""
        if valid_paths:
            self.add_images_to_viewer(valid_paths)
        else:
            QMessageBox.warning(self, "Error", "Please drop valid image files.")

    # --- Camera Logic ---
    def open_camera(self):
        # Open the custom live feed dialog
        dialog = CameraDialog(self)
        dialog.exec()  # This pauses the main app until the dialog is closed

        # Once closed, retrieve any images the user took
        new_images = dialog.captured_images

        if new_images:
            # Add them to the cleanup list
            self.temp_files_to_delete.extend(new_images)
            # Send them to the image viewer gallery
            self.add_images_to_viewer(new_images)

    def search_data(self):
        part_num = self.part_number_input.text().strip()
        stamp_type = self.type_combo.currentText()

        if not part_num:
            QMessageBox.warning(
                self, "Warning", "Please enter a Part Number to search."
            )
            return

        # Clear current UI state before starting
        self.remove_all_images()
        self.location_input.clear()
        self.box_input.clear()
        self.sub_box_input.clear()

        # Start the bouncing progress bar
        self.show_progress_dialog("Searching", f"Searching for {part_num}...")

        # Create and configure the background worker
        self.search_worker = SearchWorker(
            part_num, stamp_type, TYPE_FOLDERS_MAP, NETWORK_BASE_FOLDER, DB_PATH
        )

        # Connect signals to our handler methods
        self.search_worker.finished_success.connect(self.on_search_success)
        self.search_worker.finished_not_found.connect(self.on_search_not_found)
        self.search_worker.finished_error.connect(self.on_search_error)

        # Start the background thread
        self.search_worker.start()

    # --- Search Thread Handlers ---
    def on_search_success(self, record_data, found_images):
        self.close_progress_dialog()

        # Unpack the tuple we passed from the worker
        location, box_num, sub_box = record_data

        # Update the UI fields
        self.location_input.setText(location if location else "")
        self.box_input.setText(str(box_num) if box_num is not None else "")
        self.sub_box_input.setText(str(sub_box) if sub_box is not None else "")

        # Load the images into the viewer
        if found_images:
            self.add_images_to_viewer(found_images)
        else:
            self.viewer.set_background()

    def on_search_not_found(self, message):
        self.close_progress_dialog()

    def on_search_error(self, error_message):
        self.close_progress_dialog()
        QMessageBox.critical(self, "Database Error", f"Search failed: {error_message}")

    def save_data(self):
        part_num = self.part_number_input.text().strip()
        stamp_type = self.type_combo.currentText()
        location = self.location_input.text().strip()
        box_num = self.box_input.text().strip()
        sub_box = self.sub_box_input.text().strip()

        # Validation
        if not part_num:
            QMessageBox.warning(self, "Error", "Please provide a Part Number.")
            return

        # 1. Show the bouncing progress bar
        self.show_progress_dialog("Saving Data", "Copying images to network...")

        # 2. Create and configure the background worker
        self.worker = SaveWorker(
            part_num,
            stamp_type,
            location,
            box_num,
            sub_box,
            self.image_paths,
            TYPE_FOLDERS_MAP,
            NETWORK_BASE_FOLDER,
            DB_PATH,
        )

        # 3. Connect the worker's signals to our cleanup functions
        self.worker.finished_success.connect(self.on_save_success)
        self.worker.finished_error.connect(self.on_save_error)

        # 4. Start the thread (this runs the `run` method in the background)
        self.worker.start()

        print("Save operation started in background thread...")

    # --- New Helper Methods to handle the thread finishing ---
    def on_save_success(self):
        self.close_progress_dialog()
        QMessageBox.information(self, "Success", "Data and photos saved successfully!")

    def on_save_error(self, error_message):
        self.close_progress_dialog()
        QMessageBox.critical(self, "Database Error", f"Failed to save: {error_message}")


class SearchWorker(QThread):
    # Signals to communicate back to the GUI
    # We specify that success will send back a tuple (DB data) and a list (Image Paths)
    finished_success = pyqtSignal(tuple, list)
    finished_not_found = pyqtSignal(str)
    finished_error = pyqtSignal(str)

    def __init__(
        self, part_num, stamp_type, type_folder_map, network_base_folder, db_path
    ):
        super().__init__()
        self.part_num = part_num
        self.stamp_type = stamp_type
        self.type_folder_map = type_folder_map
        self.network_base_folder = network_base_folder
        self.db_path = db_path

    def run(self):
        try:
            # For non-rubber stamp types, we skip the DB search and just prepare an empty record tuple
            record_data = ("", "", "")
            if self.stamp_type == "Rubber Stamp":
                # 1. Search the SQLite file
                if not os.path.exists(self.db_path):
                    self.finished_not_found.emit("Database file not found.")
                    return

                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT location, box, sub_box FROM rubber_stamp WHERE part_number = ?",
                    (self.part_num,),
                )
                row = cursor.fetchone()
                conn.close()

                if not row:
                    print(f"No record found for: {self.part_num}")
                else:
                    # 2. Get photos from the folder
                    record_data = (row[0], row[1], row[2])

            # 2. File System Search
            type_folder_name = self.type_folder_map.get(
                self.stamp_type, self.stamp_type
            )
            photo_folder_path = os.path.join(
                self.network_base_folder, type_folder_name, self.part_num
            )

            found_images = []
            if os.path.exists(photo_folder_path) and os.path.isdir(photo_folder_path):
                for f in os.listdir(photo_folder_path):
                    if f.lower().endswith((".png", ".jpg", ".jpeg")):
                        found_images.append(os.path.join(photo_folder_path, f))

            # 3. Emit success and pass the data back to the main thread!
            self.finished_success.emit(record_data, found_images)

        except Exception as e:
            self.finished_error.emit(str(e))


class SaveWorker(QThread):
    # These signals communicate back to the main UI thread
    finished_success = pyqtSignal()
    finished_error = pyqtSignal(str)

    def __init__(
        self,
        part_num,
        stamp_type,
        location,
        box_num,
        sub_box,
        image_paths,
        type_folder_map,
        network_base_folder,
        db_path,
    ):
        super().__init__()
        # Pass in all the data the thread needs to do its job
        self.part_num = part_num
        self.stamp_type = stamp_type
        self.location = location
        self.box_num = box_num
        self.sub_box = sub_box
        self.image_paths = image_paths
        self.type_folder_map = type_folder_map
        self.network_base_folder = network_base_folder
        self.db_path = db_path

    def run(self):
        """This runs in the background thread."""
        try:
            # 1. Prepare Network Folder
            type_folder_name = self.type_folder_map.get(
                self.stamp_type, self.stamp_type
            )
            part_folder = os.path.join(
                self.network_base_folder, type_folder_name, self.part_num
            )
            os.makedirs(part_folder, exist_ok=True)

            # 2. Remove any existing photos not in the current staged list (This handles the case where user removed some of the existing photos before saving)
            for f in os.listdir(part_folder):
                if f.lower().endswith((".png", ".jpg", ".jpeg")):
                    try:
                        file_path = os.path.join(part_folder, f)
                        if file_path not in self.image_paths:
                            os.remove(file_path)
                    except:
                        pass  # If we can't delete, we'll just overwrite later

            # 3. Copy ALL staged photos to Network Drive
            for i, img_path in enumerate(self.image_paths):
                if part_folder.lower() in img_path.lower():
                    continue  # Skip if already in network folder

                filename = f"{self.part_num}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{i}.jpg"
                destination_path = os.path.join(part_folder, filename)
                shutil.copy(img_path, destination_path)

            if self.stamp_type == "Rubber Stamp" and (
                self.location or self.box_num or self.sub_box
            ):
                # 2. Save Data to SQLite File (The built-in Python way)
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()

                # Insert or Update (UPSERT)
                cursor.execute(
                    """INSERT INTO rubber_stamp (part_number, location, box, sub_box) 
                                VALUES (?, ?, ?, ?) 
                                ON CONFLICT(part_number) DO UPDATE SET 
                                location=excluded.location, box=excluded.box, sub_box=excluded.sub_box""",
                    (self.part_num, self.location, self.box_num, self.sub_box),
                )

                conn.commit()
                conn.close()

            # Tell the main thread we are done!
            self.finished_success.emit()

        except Exception as e:
            # Tell the main thread an error occurred!
            error_line = e.__traceback__
            line_number = error_line.tb_lineno if error_line else "unknown"
            print(f"Error in SaveWorker at line {line_number}: {str(e)}")
            self.finished_error.emit(str(e))


class CameraDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Live Camera Feed")
        self.resize(800, 600)
        self.setModal(True)  # Blocks the main window while open

        self.captured_images = []
        self.camera_index = 1  # 0 is usually front, 1 is usually back

        # --- UI Layout ---
        layout = QVBoxLayout(self)

        self.video_label = QLabel("Loading camera...")
        self.video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_label.setStyleSheet("background-color: black;")
        layout.addWidget(self.video_label, stretch=1)

        # Buttons
        btn_layout = QHBoxLayout()

        self.btn_switch = QPushButton("🔄 Switch Camera")
        self.btn_switch.clicked.connect(self.switch_camera)

        self.btn_capture = QPushButton("📸 Take Photo")
        self.btn_capture.clicked.connect(self.capture_photo)
        self.btn_capture.setStyleSheet("font-weight: bold; padding: 10px;")

        self.btn_done = QPushButton("Done")
        self.btn_done.clicked.connect(self.accept)  # Closes the dialog

        btn_layout.addWidget(self.btn_switch)
        btn_layout.addWidget(self.btn_capture)
        btn_layout.addWidget(self.btn_done)
        layout.addLayout(btn_layout)

        # --- Camera Setup ---
        # cv2.CAP_DSHOW makes camera startup and switching MUCH faster on Windows/Surface
        self.cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)

        # FORCE HIGH RESOLUTION
        # 1920x1080 is standard Full HD. You can go higher if the Surface supports it.
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

        # Optional: Force focus and brightness if the factory floor is dim
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)

        if not self.cap.isOpened():
            self.video_label.setText("Error: Could not open camera.")
            self.btn_capture.setEnabled(False)
            self.btn_switch.setEnabled(False)

        # Timer to update the video feed
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(30)  # Updates ~30 frames per second

    def update_frame(self):
        """Reads a frame from OpenCV and updates the PyQt label."""
        if not self.cap.isOpened():
            return

        ret, frame = self.cap.read()
        if ret:
            # OpenCV uses BGR, PyQt needs RGB
            rgb_image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb_image.shape
            bytes_per_line = ch * w

            # Convert to PyQt format
            q_img = QImage(
                rgb_image.data, w, h, bytes_per_line, QImage.Format.Format_RGB888
            )
            pixmap = QPixmap.fromImage(q_img)

            # Scale it to fit the window while keeping the aspect ratio
            self.video_label.setPixmap(
                pixmap.scaled(
                    self.video_label.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def switch_camera(self):
        """Toggles between camera index 0 and 1."""
        self.timer.stop()
        self.cap.release()

        # Toggle index
        new_index = 1 if self.camera_index == 0 else 0

        self.cap = cv2.VideoCapture(new_index, cv2.CAP_DSHOW)

        if not self.cap.isOpened():
            QMessageBox.warning(
                self, "Warning", "Secondary camera not found. Switching back."
            )
            # Revert to old camera
            self.cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        else:
            self.camera_index = new_index

        self.timer.start(30)

    def capture_photo(self):
        """Saves the current frame and flashes the screen slightly."""
        ret, frame = self.cap.read()
        if ret:
            timestamp = datetime.now().strftime("%H%M%S_%f")
            temp_path = f"temp_capture_{timestamp}.jpg"
            cv2.imwrite(temp_path, frame)
            self.captured_images.append(temp_path)

            # Optional: Tiny visual feedback that a photo was taken
            self.btn_capture.setText(f"📸 Taken ({len(self.captured_images)})")

    def closeEvent(self, a0):
        """Ensure the camera is released when the user closes the window with the 'X'."""
        self.timer.stop()
        if self.cap.isOpened():
            self.cap.release()
        super().closeEvent(a0)


if __name__ == "__main__":
    app = QApplication(sys.argv)

    # 1. Setup the Icon
    app_icon_path = resource_path(os.path.join("assets", "images", "logo.ico"))
    app.setWindowIcon(QIcon(app_icon_path))

    # 2. CREATE THE SPLASH SCREEN IMAGE AND CENTER IT
    # splash_path = resource_path(os.path.join("assets", "images", "splash.png"))
    # splash_pixmap = QPixmap(splash_path)
    # splash = QSplashScreen(splash_pixmap)

    # Optional: 2. CREATE THE SPLASH SCREEN TEXT
    splash = QSplashScreen()
    splash.setStyleSheet(
        "background-color: #2c3e50; color: white; font-size: 18pt; padding: 20px; border-radius: 10px;"
    )
    splash.setFixedSize(400, 200)
    splash.showMessage(
        "📸 Initializing Network Connection...",
        Qt.AlignmentFlag.AlignCenter,
        Qt.GlobalColor.white,
    )
    font = splash.font()
    font.setPixelSize(14)
    font.setBold(True)
    splash.setFont(font)

    # CENTER the splash on the primary screen
    primary_screen = app.primaryScreen()
    splash_width = splash.width()
    splash_height = splash.height()
    if primary_screen is not None:
        screen_geometry = primary_screen.geometry()
        x = (screen_geometry.width() - splash_width) // 2
        y = (screen_geometry.height() - splash_height) // 2
        splash.move(x, y)

    splash.show()

    # NEW: A helper to update the message immediately
    def update_splash(msg):
        # Align center-bottom, use white text to stand out against the blue
        splash.showMessage(
            msg,
            Qt.AlignmentFlag.AlignCenter,
            Qt.GlobalColor.white,
        )
        app.processEvents()  # Force the screen to redraw right now

    update_splash("📸 Starting Paint Photo Manager...")
    time.sleep(0.5)  # Give the user a moment to see the logo

    # # 3. CRITICAL: Process events so the splash screen actually paints itself
    # app.processEvents()

    # 4. Initialize your Main Window
    # All your init_database() and network checks happen inside here
    # window = PaintPhotoManagerApp()
    window = PaintPhotoManagerApp(splash_obj=splash)

    # 5. Hide the splash and show the main window
    time.sleep(1.5)  # Keeps the logo visible for 1.5 seconds
    splash.finish(window)
    window.showMaximized()

    sys.exit(app.exec())
