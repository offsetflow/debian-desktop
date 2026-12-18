project('desktop-compositor', 'c', subproject_dir: 'vendor')
subproject('lumen', default_options: [
  'exe_name=lumen-dwm-compositor', 'install_extras=false', 'compton=false',
  'ndebug=true', 'warning_level=1', 'c_std=c11',
])
install_symlink('picom', install_dir: get_option('bindir'), pointing_to: 'lumen-dwm-compositor')
