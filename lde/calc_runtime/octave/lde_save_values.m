function f = lde_save_values(varargin)
  % LDE: числа для текста отчёта → out/values.json (дописываются к уже сохранённым).
  %   lde_save_values('R0', 1150, 'alpha', 0.0427)   или   lde_save_values(struct('R0', 1150))
  %   вложенные структуры — пути с точкой: {=calc.real.t_inv}
  % Числа пишутся с полной точностью (%.17g): jsonencode Octave обнуляет числа меньше 1e-15.
  if nargin == 1 && isstruct(varargin{1})
    vals = varargin{1};
  else
    if mod(nargin, 2) ~= 0
      error('lde_save_values: ожидаются пары «имя, значение» или одна структура');
    end
    vals = struct();
    for i = 1:2:nargin
      vals.(varargin{i}) = varargin{i + 1};
    end
  end
  f = lde_out('values.json');
  % jsondecode может изменить последний бит числа и форму массивов. В том же
  % запуске сохраняем исходные значения, пока файл не заменили извне.
  persistent last_path last_text last_data;
  data = struct();
  if exist(f, 'file')
    previous = fileread(f);
    if strcmp(last_path, f) && strcmp(last_text, previous)
      data = last_data;
    else
      data = jsondecode(previous, 'makeValidName', false);
    end
  end
  k = fieldnames(vals);
  for i = 1:numel(k)
    data.(k{i}) = vals.(k{i});
  end
  text = lde_json(data);
  fid = fopen(f, 'w', 'n', 'UTF-8');
  fputs(fid, text);
  fclose(fid);
  last_path = f;
  last_text = text;
  last_data = data;
end

function s = lde_json(v)
  if isstruct(v) && isscalar(v)
    k = fieldnames(v);
    parts = cell(1, numel(k));
    for i = 1:numel(k)
      parts{i} = sprintf('%s: %s', jsonencode(k{i}), lde_json(v.(k{i})));
    end
    s = ['{', strjoin(parts, ', '), '}'];
  elseif ischar(v)
    % Только строки: jsonencode экранирует также табуляцию и перевод строки.
    s = jsonencode(v);
  elseif islogical(v) && isscalar(v)
    if v, s = 'true'; else, s = 'false'; end
  elseif isnumeric(v) && isscalar(v)
    if iscomplex(v)
      s = sprintf('{"re": %s, "im": %s}', lde_num(real(v)), lde_num(imag(v)));
    else
      s = lde_num(double(v));
    end
  elseif (isnumeric(v) || islogical(v)) && isvector(v)
    parts = arrayfun(@(x) lde_json(x), v, 'UniformOutput', false);
    s = ['[', strjoin(parts, ', '), ']'];
  elseif isnumeric(v) && isempty(v)
    s = '[]';
  elseif iscell(v)
    parts = cellfun(@lde_json, v, 'UniformOutput', false);
    s = ['[', strjoin(parts, ', '), ']'];
  elseif isnumeric(v)
    rows = arrayfun(@(i) lde_json(v(i, :)), 1:size(v, 1), 'UniformOutput', false);
    s = ['[', strjoin(rows, ', '), ']'];
  else
    error('lde_save_values: значение типа %s не поддерживается', class(v));
  end
end

function s = lde_num(x)
  if isnan(x) || isinf(x)
    s = 'null';
  elseif x == fix(x) && abs(x) < 1e15
    s = sprintf('%d', x);
  else
    s = sprintf('%.17g', x);
  end
end
