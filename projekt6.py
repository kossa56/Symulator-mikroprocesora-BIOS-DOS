import tkinter as tk
from tkinter import scrolledtext, messagebox, filedialog
import time

class SimulatorBIOS:
    """Symulator procesora z przerwaniami BIOS/DOS (poprawiona obsługa liczb szesnastkowych i znaków)."""

    # Mapowanie rejestrów (jak w zadaniu 5)
    REG_MAP = {
        'AX': ('AX', None), 'AH': ('AX', 'high'), 'AL': ('AX', 'low'),
        'BX': ('BX', None), 'BH': ('BX', 'high'), 'BL': ('BX', 'low'),
        'CX': ('CX', None), 'CH': ('CX', 'high'), 'CL': ('CX', 'low'),
        'DX': ('DX', None), 'DH': ('DX', 'high'), 'DL': ('DX', 'low'),
    }
    VALID_REGS = set(REG_MAP.keys())

    # Lista dostępnych przerwań
    INT_INSTRUCTIONS = ['INT10', 'INT16', 'INT21', 'INT13', 'INT1A', 'INT11', 'INT12', 'INT14', 'INT15', 'INT17']

    def __init__(self, root):
        self.root = root
        self.root.title("Symulator Mikroprocesora z przerwaniami BIOS")
        self.root.geometry("1100x800")
        self.root.resizable(True, True)

        # Stan symulatora
        self.regs = {'AX': 0, 'BX': 0, 'CX': 0, 'DX': 0}
        self.stack = []          # stos
        self.program = []        # lista linii kodu
        self.pc = -1             # licznik rozkazów
        self.running = False
        self.last_error = None

        # Bufor klawiatury (symulacja)
        self.keyboard_buffer = []

        # Tworzenie interfejsu
        self.create_widgets()
        self.update_register_display()
        self.update_program_display()

    # ------------------ Obsługa rejestrów ------------------
    def get_reg(self, name):
        base, part = self.REG_MAP[name.upper()]
        val = self.regs[base]
        if part is None:
            return val & 0xFFFF
        elif part == 'high':
            return (val >> 8) & 0xFF
        else:
            return val & 0xFF

    def set_reg(self, name, value):
        base, part = self.REG_MAP[name.upper()]
        if part is None:
            self.regs[base] = value & 0xFFFF
        else:
            current = self.regs[base]
            if part == 'high':
                new = (current & 0x00FF) | ((value & 0xFF) << 8)
            else:
                new = (current & 0xFF00) | (value & 0xFF)
            self.regs[base] = new & 0xFFFF
        self.update_register_display()

    # ------------------ Stos ------------------
    def push(self, value):
        self.stack.append(value & 0xFFFF)

    def pop(self):
        if not self.stack:
            raise ValueError("Próba zdjęcia z pustego stosu")
        return self.stack.pop()

    def push_all_regs(self):
        self.push(self.regs['AX'])
        self.push(self.regs['BX'])
        self.push(self.regs['CX'])
        self.push(self.regs['DX'])

    def pop_all_regs(self, preserve=[]):
        dx = self.pop()
        cx = self.pop()
        bx = self.pop()
        ax = self.pop()
        if 'AX' not in preserve:
            self.regs['AX'] = ax
        if 'BX' not in preserve:
            self.regs['BX'] = bx
        if 'CX' not in preserve:
            self.regs['CX'] = cx
        if 'DX' not in preserve:
            self.regs['DX'] = dx
        self.update_register_display()

    # ------------------ Parsowanie operandów ------------------
    def parse_operand(self, op):
        op = op.upper()
        if op in self.VALID_REGS:
            return ('reg', op)
        # Obsługa znaków w apostrofach, np. 'A'
        if op.startswith("'") and op.endswith("'") and len(op) == 3:
            # Pojedynczy znak ASCII
            return ('imm', ord(op[1]))
        # Obsługa liczb szesnastkowych (0x...)
        if op.startswith('0X'):
            try:
                val = int(op, 16)
                return ('imm', val)
            except ValueError:
                pass
        # Obsługa liczb dziesiętnych
        try:
            val = int(op)
            return ('imm', val)
        except ValueError:
            raise ValueError(f"Nieznany operand: {op}")

    def disassemble(self, line):
        line = line.replace(',', ' ').strip()
        if not line or line.startswith(';'):
            return None
        parts = line.split()
        if len(parts) < 3:
            raise ValueError("Za mało argumentów")
        op = parts[0].upper()
        if op not in ('MOV', 'ADD', 'SUB') and op not in self.INT_INSTRUCTIONS:
            raise ValueError(f"Nieznana instrukcja: {op}")
        if op in self.INT_INSTRUCTIONS:
            return (op, None, None)
        dest = parts[1].upper()
        src = parts[2].upper()
        if dest not in self.VALID_REGS:
            raise ValueError(f"Nieprawidłowy rejestr docelowy: {dest}")
        return (op, dest, src)

    # ------------------ Wykonanie rozkazów standardowych ------------------
    def execute_standard(self, op, dest, src):
        src_type, src_val = self.parse_operand(src)
        if src_type == 'reg':
            src_val = self.get_reg(src_val)
        dest_val = self.get_reg(dest)
        if op == 'MOV':
            result = src_val
        elif op == 'ADD':
            result = dest_val + src_val
        elif op == 'SUB':
            result = dest_val - src_val
        else:
            raise ValueError(f"Nieznana operacja: {op}")
        base, part = self.REG_MAP[dest]
        if part is None:
            result &= 0xFFFF
        else:
            result &= 0xFF
        self.set_reg(dest, result)

    # ------------------ Obsługa przerwań ------------------
    def execute_int(self, int_num):
        self.push_all_regs()
        preserve = []
        ah = self.get_reg('AH')
        al = self.get_reg('AL')
        bx = self.get_reg('BX')
        cx = self.get_reg('CX')
        dx = self.get_reg('DX')

        # INT 10h – usługi ekranowe
        if int_num == 0x10:
            if ah == 0x00:
                mode = al
                self.log_message(f"INT 10h, AH=0: ustaw tryb wideo {mode}")
            elif ah == 0x02:
                row = self.get_reg('DH')
                col = self.get_reg('DL')
                self.log_message(f"INT 10h, AH=2: ustaw kursor na wiersz {row}, kolumna {col}")
            elif ah == 0x09:
                char = chr(al) if 32 <= al < 127 else '?'
                attr = bx & 0xFF
                self.log_message(f"INT 10h, AH=9: wyświetl znak '{char}' z atrybutem {attr}")
                print(char, end='')
            else:
                self.log_message(f"INT 10h, AH={ah:02X} - nieobsługiwana funkcja")
            preserve = []

        # INT 16h – klawiatura
        elif int_num == 0x16:
            if ah == 0x00:
                self.log_message("INT 16h, AH=0: oczekiwanie na znak")
                key = self.get_key_from_user()
                if key:
                    self.set_reg('AL', ord(key[0]) & 0xFF)
                    self.set_reg('AH', 0)  # skan kod – uproszczone
                preserve = ['AX']
            elif ah == 0x01:
                if self.keyboard_buffer:
                    self.log_message("INT 16h, AH=1: klawisz dostępny")
                    # W rzeczywistości ZF=0, ale nie mamy flag
                else:
                    self.log_message("INT 16h, AH=1: brak klawisza")
                preserve = []
            else:
                self.log_message(f"INT 16h, AH={ah:02X} - nieobsługiwana funkcja")
                preserve = []

        # INT 21h – usługi DOS
        elif int_num == 0x21:
            if ah == 0x01:
                key = self.get_key_from_user()
                if key:
                    self.set_reg('AL', ord(key[0]) & 0xFF)
                preserve = ['AX']
            elif ah == 0x02:
                # Pobierz DL z rejestru DX
                dl = dx & 0xFF
                char = chr(dl) if 32 <= dl < 127 else '?'
                self.log_message(f"INT 21h, AH=2: wyświetl znak '{char}'")
                print(char, end='')
                preserve = []
            elif ah == 0x09:
                self.log_message(f"INT 21h, AH=9: wyświetl łańcuch spod adresu DS:DX={dx:04X}")
                preserve = []
            elif ah == 0x4C:
                self.log_message("INT 21h, AH=4Ch: zakończenie programu")
                self.running = False
                preserve = []
            else:
                self.log_message(f"INT 21h, AH={ah:02X} - nieobsługiwana funkcja")
                preserve = []

        # INT 13h – dysk
        elif int_num == 0x13:
            if ah == 0x02:
                drive = dl
                head = dh
                track = ch
                sector = cl
                count = al
                self.log_message(f"INT 13h, AH=2: czytaj {count} sektorów z dysku {drive}, głowica {head}, ścieżka {track}, sektor {sector}")
            else:
                self.log_message(f"INT 13h, AH={ah:02X} - nieobsługiwana funkcja")
            preserve = []

        # INT 1Ah – zegar RTC
        elif int_num == 0x1A:
            if ah == 0x00:
                ticks = int(time.time() * 18.2) & 0xFFFFFFFF
                self.set_reg('CX', (ticks >> 16) & 0xFFFF)
                self.set_reg('DX', ticks & 0xFFFF)
                self.log_message(f"INT 1Ah, AH=0: odczytano licznik = {ticks:08X}")
                preserve = ['CX', 'DX']
            elif ah == 0x01:
                self.log_message("INT 1Ah, AH=1: ustawianie licznika (symulacja)")
                preserve = []
            else:
                self.log_message(f"INT 1Ah, AH={ah:02X} - nieobsługiwana funkcja")
                preserve = []

        # INT 11h – wykrywanie sprzętu
        elif int_num == 0x11:
            equipment = 0x1234  # przykładowa wartość
            self.set_reg('AX', equipment)
            self.log_message(f"INT 11h: sprzęt = {equipment:04X}")
            preserve = ['AX']

        # INT 12h – pamięć
        elif int_num == 0x12:
            memory = 640
            self.set_reg('AX', memory)
            self.log_message(f"INT 12h: pamięć = {memory} kB")
            preserve = ['AX']

        # INT 14h – port szeregowy
        elif int_num == 0x14:
            if ah == 0x00:
                self.log_message(f"INT 14h, AH=0: inicjalizacja portu COM{dx+1}")
            else:
                self.log_message(f"INT 14h, AH={ah:02X} - nieobsługiwana funkcja")
            preserve = []

        # INT 15h – funkcje systemowe
        elif int_num == 0x15:
            if ah == 0x86:
                delay = cx * 65536 + dx  # mikrosekundy
                self.log_message(f"INT 15h, AH=86h: oczekiwanie {delay} µs")
                time.sleep(delay / 1e6)
            else:
                self.log_message(f"INT 15h, AH={ah:02X} - nieobsługiwana funkcja")
            preserve = []

        # INT 17h – drukarka
        elif int_num == 0x17:
            if ah == 0x00:
                char = chr(al) if 32 <= al < 127 else '?'
                printer = dx
                self.log_message(f"INT 17h, AH=0: drukowanie '{char}' na drukarce {printer}")
            else:
                self.log_message(f"INT 17h, AH={ah:02X} - nieobsługiwana funkcja")
            preserve = []

        else:
            self.log_message(f"Nieznane przerwanie INT {int_num:02X}h")
            preserve = []

        self.pop_all_regs(preserve)

    def get_key_from_user(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Wejście z klawiatury")
        dialog.geometry("300x150")
        dialog.transient(self.root)
        dialog.grab_set()
        result = tk.StringVar()
        tk.Label(dialog, text="Wprowadź znak:").pack(pady=10)
        entry = tk.Entry(dialog)
        entry.pack(pady=5)
        entry.focus()
        def on_ok():
            result.set(entry.get())
            dialog.destroy()
        tk.Button(dialog, text="OK", command=on_ok).pack(pady=5)
        self.root.wait_window(dialog)
        key = result.get()
        if key:
            return key[0]
        return None

    # ------------------ Główna pętla wykonawcza ------------------
    def step(self):
        self.clear_error()
        if self.pc < 0 or self.pc >= len(self.program):
            self.log_error("Brak programu lub koniec programu.")
            self.running = False
            return False

        while self.pc < len(self.program):
            line = self.program[self.pc].strip()
            if line and not line.startswith(';'):
                break
            self.pc += 1

        if self.pc >= len(self.program):
            self.log_error("Koniec programu.")
            self.running = False
            return False

        line = self.program[self.pc].strip()
        try:
            op, dest, src = self.disassemble(line)
            if op in self.INT_INSTRUCTIONS:
                int_num = int(op[3:], 16)
                self.execute_int(int_num)
            else:
                self.execute_standard(op, dest, src)
            self.pc += 1
            self.update_program_display()
            return True
        except Exception as e:
            self.log_error(f"Błąd w linii {self.pc+1}: {e}")
            self.running = False
            self.update_program_display()
            return False

    def run_all(self):
        self.clear_error()
        if not self.program:
            self.log_error("Program jest pusty.")
            return
        self.reset_execution()
        self.running = True
        while self.running and self.pc < len(self.program):
            if not self.step():
                break
        if self.pc >= len(self.program):
            self.log_error("Program zakończony.")

    # ------------------ Interfejs GUI ------------------
    def create_widgets(self):
        # Główne okno podzielone na panele
        main_panel = tk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_panel.pack(fill=tk.BOTH, expand=True)

        # Lewy panel – edytor programu
        left_frame = tk.Frame(main_panel)
        main_panel.add(left_frame, width=500)

        tk.Label(left_frame, text="Program (jedna instrukcja na linię):", font=('Arial', 10, 'bold')).pack(anchor=tk.W)

        text_frame = tk.Frame(left_frame)
        text_frame.pack(fill=tk.BOTH, expand=True)

        self.line_numbers = tk.Text(text_frame, width=4, padx=3, takefocus=0, border=0,
                                    background='lightgrey', state='disabled')
        self.line_numbers.pack(side=tk.LEFT, fill=tk.Y)

        self.program_text = scrolledtext.ScrolledText(text_frame, wrap=tk.NONE, font=('Courier', 10))
        self.program_text.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.program_text.bind('<KeyRelease>', self.on_text_change)
        self.program_text.bind('<MouseWheel>', self.on_text_change)
        self.program_text.bind('<Button-1>', self.on_text_change)
        self.update_line_numbers()

        btn_frame = tk.Frame(left_frame)
        btn_frame.pack(fill=tk.X, pady=5)
        tk.Button(btn_frame, text="Wczytaj z pliku", command=self.load_file).pack(side=tk.LEFT, padx=2)
        tk.Button(btn_frame, text="Zapisz do pliku", command=self.save_file).pack(side=tk.LEFT, padx=2)
        tk.Button(btn_frame, text="Reset rejestrów", command=self.reset_registers).pack(side=tk.LEFT, padx=2)
        tk.Button(btn_frame, text="Pomoc", command=self.show_help).pack(side=tk.LEFT, padx=2)

        # Środkowy panel – rejestry i stos
        center_frame = tk.Frame(main_panel, bg='#f0f0f0')
        main_panel.add(center_frame, width=300)

        tk.Label(center_frame, text="Rejestry:", font=('Arial', 12, 'bold'), bg='#f0f0f0').pack(pady=5)

        reg_display = tk.Frame(center_frame, bg='#f0f0f0')
        reg_display.pack(pady=5)

        self.reg_labels = {}
        regs_order = ['AX', 'BX', 'CX', 'DX']
        for i, reg in enumerate(regs_order):
            tk.Label(reg_display, text=reg, font=('Courier', 10, 'bold'), bg='#f0f0f0').grid(row=i*2, column=0, sticky=tk.W, pady=(5,0))
            self.reg_labels[reg] = tk.Label(reg_display, text="0 (0x0000)", font=('Courier', 10), bg='white', relief=tk.SUNKEN, width=20, anchor=tk.W)
            self.reg_labels[reg].grid(row=i*2, column=1, padx=5, pady=(5,0))
            high_name = reg[0] + 'H'
            low_name = reg[0] + 'L'
            tk.Label(reg_display, text=f"{high_name}:", font=('Courier', 8), bg='#f0f0f0').grid(row=i*2+1, column=0, sticky=tk.W, padx=(10,0))
            self.reg_labels[high_name] = tk.Label(reg_display, text="0", font=('Courier', 8), bg='white', relief=tk.SUNKEN, width=5)
            self.reg_labels[high_name].grid(row=i*2+1, column=1, sticky=tk.W, padx=5)
            tk.Label(reg_display, text=f"{low_name}:", font=('Courier', 8), bg='#f0f0f0').grid(row=i*2+1, column=1, sticky=tk.E, padx=(50,0))
            self.reg_labels[low_name] = tk.Label(reg_display, text="0", font=('Courier', 8), bg='white', relief=tk.SUNKEN, width=5)
            self.reg_labels[low_name].grid(row=i*2+1, column=1, sticky=tk.E, padx=(0,5))

        tk.Label(center_frame, text="Stos (od góry):", font=('Arial', 10, 'bold'), bg='#f0f0f0').pack(pady=(10,0))
        self.stack_listbox = tk.Listbox(center_frame, height=8, font=('Courier', 10))
        self.stack_listbox.pack(pady=5, padx=5, fill=tk.X)

        exec_frame = tk.Frame(center_frame, bg='#f0f0f0')
        exec_frame.pack(pady=10)
        tk.Button(exec_frame, text="Uruchom wszystko", command=self.run_all, width=15).pack(pady=2)
        tk.Button(exec_frame, text="Krok", command=self.step, width=15).pack(pady=2)
        tk.Button(exec_frame, text="Reset wykonania", command=self.reset_execution, width=15).pack(pady=2)

        # Prawy panel – opisy przerwań
        right_frame = tk.Frame(main_panel)
        main_panel.add(right_frame, width=250)

        tk.Label(right_frame, text="Opis przerwań BIOS/DOS", font=('Arial', 11, 'bold')).pack(pady=5)

        self.int_description = tk.Text(right_frame, wrap=tk.WORD, height=30, font=('Arial', 9))
        self.int_description.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.insert_int_descriptions()

        # Dolny panel – komunikaty
        bottom_frame = tk.Frame(self.root)
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Label(bottom_frame, text="Komunikaty:", font=('Arial', 10, 'bold')).pack(anchor=tk.W)
        self.message_text = tk.Text(bottom_frame, height=5, wrap=tk.WORD, bg='#f0f0f0')
        self.message_text.pack(fill=tk.X, padx=5, pady=5)

        self.insert_example_program()

    def insert_int_descriptions(self):
        desc = """
INT 10h – usługi ekranowe (BIOS)
  AH=00h: ustaw tryb wideo (AL = tryb)
  AH=02h: ustaw pozycję kursora (DH = wiersz, DL = kolumna)
  AH=09h: wyświetl znak z atrybutem (AL = znak, BL = atrybut)

INT 16h – obsługa klawiatury (BIOS)
  AH=00h: czytaj znak (wynik w AX: AL = ASCII, AH = skan)
  AH=01h: sprawdź bufor (ZF=1 jeśli brak)

INT 21h – usługi DOS
  AH=01h: czytaj znak z echem (wynik w AL)
  AH=02h: wyświetl znak (DL = znak)
  AH=09h: wyświetl łańcuch (DS:DX = adres, zakończony '$')
  AH=4Ch: zakończ program

INT 13h – obsługa dysku (BIOS)
  AH=02h: czytaj sektory (AL = liczba, CH = cylinder, CL = sektor, DH = głowica, DL = napęd)

INT 1Ah – zegar RTC (BIOS)
  AH=00h: czytaj licznik (wynik CX:DX)
  AH=01h: ustaw licznik

INT 11h – wykrywanie sprzętu (BIOS)
  Zwraca w AX listę urządzeń

INT 12h – pamięć (BIOS)
  Zwraca w AX rozmiar pamięci w kB

INT 14h – port szeregowy (BIOS)
  AH=00h: inicjalizacja (DX = port)

INT 15h – funkcje systemowe (BIOS)
  AH=86h: czekaj (CX:DX = mikrosekundy)

INT 17h – drukarka (BIOS)
  AH=00h: drukuj znak (AL = znak, DX = port)
"""
        self.int_description.insert(tk.END, desc)
        self.int_description.config(state='disabled')

    def insert_example_program(self):
        example = """; Program testujący przerwania
MOV AX, 0x0201  ; AH=02, AL=01 (tryb tekstowy)
INT10           ; INT 10h, AH=2 – ustaw tryb (symulacja)
MOV AH, 2
MOV DL, 'A'
INT21           ; INT 21h, AH=2 – wyświetl 'A'
MOV AH, 1
INT21           ; INT 21h, AH=1 – czekaj na znak
MOV AH, 0x4C
INT21           ; INT 21h, AH=4Ch – zakończ program
"""
        self.program_text.insert('1.0', example)
        self.on_text_change()

    def log_message(self, msg):
        self.message_text.insert(tk.END, msg + "\n")
        self.message_text.see(tk.END)

    def log_error(self, msg):
        self.message_text.insert(tk.END, "BŁĄD: " + msg + "\n")
        self.message_text.see(tk.END)

    def clear_error(self):
        self.message_text.delete('1.0', tk.END)

    def update_register_display(self):
        for reg, val in self.regs.items():
            self.reg_labels[reg].config(text=f"{val} (0x{val:04X})")
            self.reg_labels[reg[0]+'H'].config(text=str((val>>8)&0xFF))
            self.reg_labels[reg[0]+'L'].config(text=str(val&0xFF))

        # Aktualizacja stosu
        self.stack_listbox.delete(0, tk.END)
        for val in reversed(self.stack):
            self.stack_listbox.insert(tk.END, f"0x{val:04X} ({val})")

    def update_program_display(self):
        self.program_text.tag_remove("current", '1.0', tk.END)
        if self.pc >= 0 and self.pc < len(self.program):
            line_start = f"{self.pc+1}.0"
            line_end = f"{self.pc+1}.end"
            self.program_text.tag_add("current", line_start, line_end)
            self.program_text.tag_config("current", background='yellow')

    def on_text_change(self, event=None):
        self.update_line_numbers()
        self.update_program_list()

    def update_line_numbers(self):
        self.line_numbers.config(state='normal')
        self.line_numbers.delete('1.0', tk.END)
        content = self.program_text.get('1.0', tk.END)
        lines = content.split('\n')
        line_numbers_str = "\n".join(str(i+1) for i in range(len(lines)))
        self.line_numbers.insert('1.0', line_numbers_str)
        self.line_numbers.config(state='disabled')

    def update_program_list(self):
        content = self.program_text.get('1.0', tk.END)
        self.program = [line.rstrip() for line in content.split('\n')]

    def reset_registers(self):
        for r in self.regs:
            self.regs[r] = 0
        self.stack.clear()
        self.update_register_display()

    def reset_execution(self):
        self.pc = 0
        self.running = False
        self.update_program_display()

    def load_file(self):
        fname = filedialog.askopenfilename(filetypes=[("Pliki tekstowe", "*.txt")])
        if not fname: return
        try:
            with open(fname, 'r', encoding='utf-8') as f:
                self.program_text.delete('1.0', tk.END)
                self.program_text.insert('1.0', f.read())
            self.on_text_change()
            self.reset_execution()
        except Exception as e:
            messagebox.showerror("Błąd", str(e))

    def save_file(self):
        fname = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Pliki tekstowe", "*.txt")])
        if not fname: return
        try:
            with open(fname, 'w', encoding='utf-8') as f:
                f.write(self.program_text.get('1.0', tk.END))
            messagebox.showinfo("Info", "Zapisano")
        except Exception as e:
            messagebox.showerror("Błąd", str(e))

    def show_help(self):
        help_text = """
INSTRUKCJA:
- Program wpisujemy w lewym panelu.
- Dozwolone instrukcje: MOV, ADD, SUB oraz przerwania: INT10, INT16, INT21, INT13, INT1A, INT11, INT12, INT14, INT15, INT17.
- Argumenty mogą być rejestrami, liczbami dziesiętnymi, szesnastkowymi (z prefiksem 0x) lub znakami w apostrofach (np. 'A').
- Przerwania korzystają z rejestrów do przekazywania parametrów (np. AH = numer funkcji).
- Po wywołaniu INT, rejestry są zapisywane na stos, a następnie przywracane z wyjątkiem rejestrów wynikowych.
- Tryb krokowy (Krok) pozwala śledzić wykonanie.
- Opis przerwań znajduje się w prawym panelu.
        """
        messagebox.showinfo("Pomoc", help_text)

if __name__ == "__main__":
    root = tk.Tk()
    app = SimulatorBIOS(root)
    root.mainloop()