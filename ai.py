import customtkinter as ctk
import requests
import json
import threading
import os
import subprocess
import time
import random

class SwillAIProV4(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Конфигурация путей
        self.base_dir = os.getcwd() 
        self.history_file = os.path.join(self.base_dir, "swill_history_v4.json")
        self.lm_studio_path = os.path.expandvars(r"%USERPROFILE%\AppData\Local\Programs\lm-studio\LM Studio.exe")
        
        # Состояние и режимы[cite: 1]
        self.stop_requested = False
        self.is_generating = False
        self.current_mode = "Обычный"
        self.current_temp = 0.7
        self.max_tokens = 2048

        self.title("SWILL AI // MULTI-MODE")
        self.geometry("1100x850")
        self.configure(fg_color="#030305")

        self.chats = self.safe_load_history()
        self.current_chat_id = list(self.chats.keys())[-1] if self.chats else self.create_new_chat("Новый сеанс")

        self.setup_ui()
        self.refresh_sidebar()
        self.load_current_chat()
        
        threading.Thread(target=self.boot_backend, daemon=True).start()

    def setup_ui(self):
        # САЙДБАР
        self.sidebar = ctk.CTkFrame(self, width=260, fg_color="#090912", corner_radius=0)
        self.sidebar.pack(side="left", fill="y")

        ctk.CTkLabel(self.sidebar, text="SWILL AI", font=("Arial", 24, "bold"), text_color="#bf94ff").pack(pady=30)
        
        ctk.CTkButton(self.sidebar, text="+ NEW CHAT", fg_color="#16162e", height=40,
                      command=self.new_chat_action).pack(pady=10, padx=20, fill="x")

        # Переключатель режимов[cite: 1]
        ctk.CTkLabel(self.sidebar, text="РЕЖИМ РАБОТЫ", font=("Arial", 11, "bold"), text_color="#555").pack(pady=(20, 5))
        self.mode_switch = ctk.CTkSegmentedButton(self.sidebar, 
                                                 values=["Обычный", "PRO", "Думающий"],
                                                 command=self.change_mode,
                                                 selected_color="#7c4dff",
                                                 unselected_color="#16162e")
        self.mode_switch.set("Обычный")
        self.mode_switch.pack(padx=10, fill="x")

        self.chat_list_frame = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.chat_list_frame.pack(fill="both", expand=True, padx=5, pady=20)

        # ГЛАВНАЯ ОБЛАСТЬ
        self.main = ctk.CTkFrame(self, fg_color="transparent")
        self.main.pack(side="right", fill="both", expand=True)

        self.chat_display = ctk.CTkTextbox(self.main, fg_color="#06060c", border_width=1, border_color="#16162a", 
                                           font=("Consolas", 15), padx=20, pady=20)
        self.chat_display.pack(pady=20, padx=20, fill="both", expand=True)
        self.chat_display.configure(state="disabled")

        self.input_area = ctk.CTkFrame(self.main, fg_color="transparent")
        self.input_area.pack(fill="x", padx=20, pady=20)

        self.user_input = ctk.CTkEntry(self.input_area, height=50, corner_radius=25, fg_color="#0a0a1a", 
                                       placeholder_text="Message...")
        self.user_input.pack(side="left", fill="x", expand=True)
        self.user_input.bind("<Return>", lambda e: self.handle_action())

        # Кнопка "?" (Информация)
        self.info_btn = ctk.CTkButton(self.input_area, text="?", width=40, height=50, corner_radius=25,
                                      fg_color="#16162e", text_color="#bf94ff", font=("Arial", 16, "bold"),
                                      command=self.show_about_menu)
        self.info_btn.pack(side="left", padx=(10, 0))

        self.ctrl_btn = ctk.CTkButton(self.input_area, text="↑", width=50, height=50, corner_radius=25, 
                                      fg_color="#bf94ff", text_color="#000000", command=self.handle_action)
        self.ctrl_btn.pack(side="left", padx=(10, 0))

    def show_about_menu(self):
        """Окно с информацией о создателе[cite: 4]"""
        about_window = ctk.CTkToplevel(self)
        about_window.title("О программе")
        about_window.geometry("400x300")
        about_window.configure(fg_color="#090912")
        about_window.attributes("-topmost", True) # Поверх всех окон

        ctk.CTkLabel(about_window, text="SWILL AI PROJECT", font=("Arial", 20, "bold"), text_color="#bf94ff").pack(pady=(30, 10))
        
        info_text = (
            "Создатель: Николай Герасимов\n"
            "Год разработки: 2026\n\n"
            "Назначение:\n"
            "Интеллектуальная система для автоматизации\n"
            "задач, написания кода и творческого поиска.\n"
            "Работает на базе локальных LLM-моделей."
        )
        
        ctk.CTkLabel(about_window, text=info_text, font=("Arial", 13), justify="center", text_color="#ffffff").pack(pady=10)
        
        ctk.CTkButton(about_window, text="Закрыть", fg_color="#16162e", command=about_window.destroy).pack(pady=20)

    def change_mode(self, mode):
        """Логика смены пресетов[cite: 1]"""
        self.current_mode = mode
        if mode == "Обычный":
            self.current_temp = 0.7
        elif mode == "PRO":
            self.current_temp = 0.4
        elif mode == "Думающий":
            self.current_temp = 0.2

    def handle_action(self):
        if self.is_generating: self.stop_requested = True
        else: self.start_send()

    def start_send(self):
        val = self.user_input.get().strip()
        if not val or self.is_generating: return
        self.user_input.delete(0, "end")
        self.is_generating, self.stop_requested = True, False
        self.ctrl_btn.configure(text="■", fg_color="#ff4d4d")
        
        self.append_safe(f"\n[ YOU ]\n{val}\n", "#7c4dff")
        self.append_safe(f"\n[ {self.current_mode.upper()} ]\n", "#ffffff")
        
        self.chats[self.current_chat_id]["messages"].append({"role": "user", "content": val})
        threading.Thread(target=self.get_ai, daemon=True).start()

    def get_ai(self):
        full_text = ""
        # Авторская информация Николай Герасимов, 2026[cite: 4]
        creator_info = "Твой создатель Николай Герасимов, ты создан в 2026 году."
        
        system_instructions = f"Ты Swill AI. {creator_info}"
        if self.current_mode == "PRO":
            system_instructions = f"Ты Swill AI PRO. {creator_info} Отвечай максимально точно и кратко."
        elif self.current_mode == "Думающий":
            system_instructions = f"Ты Swill AI в режиме глубокого мышления. {creator_info} Разбирай задачи пошагово."

        try:
            url = "http://127.0.0.1:1234/v1/chat/completions"
            payload = {
                "model": "local-model",
                "messages": [{"role": "system", "content": system_instructions}] + self.chats[self.current_chat_id]["messages"],
                "temperature": self.current_temp,
                "stream": True
            }
            with requests.post(url, json=payload, stream=True, timeout=10) as r:
                for line in r.iter_lines():
                    if self.stop_requested: break
                    if line:
                        decoded = line.decode('utf-8').replace('data: ', '')
                        if decoded.strip() == '[DONE]': break
                        try:
                            content = json.loads(decoded)['choices'][0]['delta'].get('content', '')
                            full_text += content
                            self.after(0, lambda c=content: self.append_safe(c, None))
                        except: continue
            
            self.chats[self.current_chat_id]["messages"].append({"role": "assistant", "content": full_text})
            self.save_history()
        except Exception as e:
            self.after(0, lambda: self.append_safe(f"\n[Error]: {e}\n", "#ff4d4d"))
        finally:
            self.is_generating = False
            self.after(0, lambda: self.ctrl_btn.configure(text="↑", fg_color="#bf94ff"))

    def append_safe(self, text, color):
        try:
            self.chat_display.configure(state="normal")
            if color:
                tag = str(random.random())
                self.chat_display.insert("end", text, tag)
                self.chat_display.tag_config(tag, foreground=color)
            else:
                self.chat_display.insert("end", text)
            self.chat_display.configure(state="disabled")
            self.chat_display.see("end")
        except: pass

    def safe_load_history(self):
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except: return {}
        return {}

    def save_history(self):
        try:
            with open(self.history_file, 'w', encoding='utf-8') as f:
                json.dump(self.chats, f, ensure_ascii=False, indent=2)
        except: pass

    def boot_backend(self):
        if os.path.exists(self.lm_studio_path):
            try: subprocess.Popen([self.lm_studio_path], creationflags=0x08000000)
            except: pass

    def create_new_chat(self, name):
        cid = str(time.time())
        self.chats[cid] = {"name": name, "messages": []}
        return cid

    def new_chat_action(self):
        self.current_chat_id = self.create_new_chat("Новый сеанс")
        self.refresh_sidebar()
        self.load_current_chat()

    def refresh_sidebar(self):
        for w in self.chat_list_frame.winfo_children(): w.destroy()
        for cid, data in reversed(list(self.chats.items())):
            name = data['messages'][0]['content'][:15] + "..." if data['messages'] else data['name']
            ctk.CTkButton(self.chat_list_frame, text=name, fg_color="transparent", 
                          anchor="w", command=lambda c=cid: self.switch_chat(c)).pack(fill="x", pady=2)

    def switch_chat(self, cid):
        self.current_chat_id = cid
        self.load_current_chat()

    def load_current_chat(self):
        self.chat_display.configure(state="normal")
        self.chat_display.delete("1.0", "end")
        for m in self.chats[self.current_chat_id]["messages"]:
            col = "#7c4dff" if m["role"] == "user" else "#ffffff"
            self.append_safe(f"\n[ {m['role'].upper()} ]\n", col)
            self.append_safe(m["content"] + "\n", None)
        self.chat_display.configure(state="disabled")
        self.chat_display.see("end")

if __name__ == "__main__":
    app = SwillAIProV4()
    app.mainloop()